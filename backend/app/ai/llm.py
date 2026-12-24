"""Every call to the LLM provider goes through this file, so switching provider
means changing only this module.

Behaviour the rest of the app relies on:
- No key            -> is_enabled() is False; generate_json raises AIDisabled (HTTP 503).
- Rate limited      -> one retry after the wait Google asks for (capped), then AIBusy.
- Bad key / outage  -> AIFailed with a plain message; nothing outside the AI pages breaks.
"""

import json
import logging
import re
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger("northwind.ai")
T = TypeVar("T", bound=BaseModel)

MAX_RETRY_WAIT_SECONDS = 30
DISABLED_MESSAGE = "AI features are off: no API key set."
BUSY_MESSAGE = "The AI service is busy, try again in a minute."


class AIError(Exception):
    status_code = 502

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class AIDisabled(AIError):
    status_code = 503


class AIBusy(AIError):
    status_code = 503


class AIFailed(AIError):
    status_code = 502


_client = None
_client_key: tuple | None = None


def is_enabled() -> bool:
    return bool(get_settings().gemini_api_key)


def model_name() -> str:
    return get_settings().gemini_model


def _get_client():
    global _client, _client_key
    settings = get_settings()
    key = (settings.gemini_api_key, settings.gemini_base_url, settings.gemini_timeout_seconds)
    if _client is None or _client_key != key:
        from google import genai
        from google.genai import types

        _client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                base_url=settings.gemini_base_url or None,
                timeout=settings.gemini_timeout_seconds * 1000,
                # We do our own single, polite retry on 429; no hidden SDK retries.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        _client_key = key
    return _client


def _retry_delay_seconds(err) -> float:
    """Google puts the wait in a RetryInfo detail, e.g. {"retryDelay": "17s"}."""
    blob = json.dumps(getattr(err, "details", None) or getattr(err, "response_json", None) or {}, default=str)
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', blob)
    return float(m.group(1)) if m else 10.0


def _call(system: str, user: str, schema: type[T]) -> T:
    from google.genai import types

    response = _get_client().models.generate_content(
        model=model_name(),
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    text = response.text or ""
    try:
        return schema.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise AIFailed(f"The AI returned a reply in an unexpected format ({type(e).__name__}).") from e


def generate_json(system: str, user: str, schema: type[T]) -> T:
    if not is_enabled():
        raise AIDisabled(DISABLED_MESSAGE)
    from google.genai import errors

    for attempt in (1, 2):
        try:
            return _call(system, user, schema)
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code == 429:
                if attempt == 1:
                    wait = min(_retry_delay_seconds(e), MAX_RETRY_WAIT_SECONDS)
                    log.warning("Gemini rate limit; retrying once in %.1fs", wait)
                    time.sleep(wait)
                    continue
                raise AIBusy(BUSY_MESSAGE) from e
            if code in (400, 401, 403) and "API key" in (getattr(e, "message", "") or str(e)):
                raise AIFailed("The AI service rejected the API key. Check GEMINI_API_KEY.") from e
            if code == 404:
                raise AIFailed(f"The AI model '{model_name()}' was not found. Check GEMINI_MODEL.") from e
            if code is not None and code >= 500:
                raise AIFailed("The AI service is having problems right now. Try again shortly.") from e
            raise AIFailed(f"The AI request failed ({code}): {getattr(e, 'message', '') or e}") from e
        except AIError:
            raise
        except Exception as e:  # network errors, timeouts
            log.exception("Gemini call failed")
            raise AIFailed(f"Could not reach the AI service ({type(e).__name__}).") from e
    raise AIBusy(BUSY_MESSAGE)

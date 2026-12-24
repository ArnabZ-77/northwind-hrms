"""Every call to the LLM provider goes through this file, so switching provider
means changing only this module.

Behaviour the rest of the app relies on:
- No key              -> is_enabled() is False; generate_json raises AIDisabled (HTTP 503).
- Rate limited (429)  -> the next model at once; the last model retries once after Google's wait.
- Overloaded (500/503)-> one quick retry, then the next model.
- Timed out (504)     -> the next model straight away.
- Model not found     -> the next model (logged; check GEMINI_MODEL).
- Every model failed  -> AIBusy: "The AI service is busy, try again in a minute."
- Daily quota used up -> that model is skipped until Google's reset time; when every model is
  out, the reply is immediate ("daily free-tier limit has been used up...") and costs no call.
- A model that just failed is skipped for a few minutes (circuit breaker), so one
  overloaded model costs the first question its timeout, not every question.
- Bad key             -> AIFailed with a plain message; nothing outside the AI pages breaks.

The model chain is GEMINI_MODEL followed by GEMINI_FALLBACK_MODELS. During testing
on 24 Dec 2026 gemini-3.8-flash and gemini-3.7-flash were returning "high demand"
503s and 504s while gemini-3.6-flash and gemini-3.5-flash answered correctly, so a
single-model setup would have failed a reviewer's ten questions.
"""

import contextvars
import json
import logging
import re
import threading
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger("northwind.ai")
T = TypeVar("T", bound=BaseModel)

MAX_RETRY_WAIT_SECONDS = 30
OVERLOAD_BACKOFF_SECONDS = (2.0,)
COOLDOWN_SECONDS = 300          # overloaded, rate limited or timing out
NOT_FOUND_COOLDOWN_SECONDS = 3600
DISABLED_MESSAGE = "AI features are off: no API key set."
BUSY_MESSAGE = "The AI service is busy, try again in a minute."
QUOTA_MESSAGE = ("The AI's daily free-tier limit has been used up. It resets in about {hours}. "
                 "An admin can turn on billing for the Gemini API key to remove this limit.")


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
_model_used: contextvars.ContextVar[str | None] = contextvars.ContextVar("model_used", default=None)
_cooldown: dict[str, tuple[float, str]] = {}  # model -> (until, reason)
_cooldown_lock = threading.Lock()


def _cool(model: str, seconds: float, reason: str = "unavailable") -> None:
    with _cooldown_lock:
        _cooldown[model] = (time.monotonic() + seconds, reason)


def _warm(model: str) -> None:
    with _cooldown_lock:
        _cooldown.pop(model, None)


def reset_cooldowns() -> None:
    with _cooldown_lock:
        _cooldown.clear()


def _ordered_chain() -> list[str]:
    """Models not cooling down first (in configured order), then cooling ones (soonest back first)."""
    now = time.monotonic()
    with _cooldown_lock:
        cooling = {m: t for m, (t, _) in _cooldown.items() if t > now}
    chain = model_chain()
    ready = [m for m in chain if m not in cooling]
    return ready + sorted((m for m in chain if m in cooling), key=lambda m: cooling[m])


def is_enabled() -> bool:
    return bool(get_settings().gemini_api_key)


def model_name() -> str:
    """The configured primary model. Cache keys use this, so a fallback answer is reused too."""
    return get_settings().gemini_model


def model_chain() -> list[str]:
    s = get_settings()
    chain = [s.gemini_model] + [m.strip() for m in s.gemini_fallback_models.split(",") if m.strip()]
    return list(dict.fromkeys(chain))  # keep order, drop duplicates


def model_used() -> str:
    """The model that produced the last successful reply in this request."""
    return _model_used.get() or model_name()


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
                # Retries are decided here, model by model; no hidden SDK retries.
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        _client_key = key
    return _client


def _daily_quota_wait() -> float | None:
    """Seconds until the first model comes back, if every model has used its daily quota."""
    now = time.monotonic()
    with _cooldown_lock:
        states = [_cooldown.get(m) for m in model_chain()]
    if states and all(st and st[1] == "daily" and st[0] > now for st in states):
        return min(st[0] for st in states) - now
    return None


def _hours(seconds: float) -> str:
    h = round(seconds / 3600)
    return f"{h} hours" if h >= 2 else ("1 hour" if seconds >= 1800 else f"{max(int(seconds // 60), 1)} minutes")


def _is_daily_quota(err) -> bool:
    blob = json.dumps(getattr(err, "details", None) or getattr(err, "response_json", None) or {}, default=str)
    return "PerDay" in blob


def _retry_delay_seconds(err) -> float:
    """Google puts the wait in a RetryInfo detail, e.g. {"retryDelay": "17s"}."""
    blob = json.dumps(getattr(err, "details", None) or getattr(err, "response_json", None) or {}, default=str)
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', blob)
    return float(m.group(1)) if m else 10.0


def _call(model: str, system: str, user: str, schema: type[T]) -> T:
    from google.genai import types

    response = _get_client().models.generate_content(
        model=model,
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

    _model_used.set(None)
    wait_all = _daily_quota_wait()
    if wait_all is not None:
        # Every model is out of quota for the day: answer at once, spend nothing.
        raise AIBusy(QUOTA_MESSAGE.format(hours=_hours(wait_all)))
    chain = _ordered_chain()
    for index, model in enumerate(chain):
        last = index == len(chain) - 1
        rate_limited = overloaded = 0
        while True:
            try:
                result = _call(model, system, user, schema)
                _model_used.set(model)
                _warm(model)
                if index:
                    log.warning("Answered by fallback model %s", model)
                return result
            except errors.APIError as e:
                code = getattr(e, "code", None)
                message = getattr(e, "message", "") or str(e)
                if code in (400, 401, 403) and "API key" in message:
                    raise AIFailed("The AI service rejected the API key. Check GEMINI_API_KEY.") from e
                if code == 429:
                    delay = _retry_delay_seconds(e)
                    daily = _is_daily_quota(e)
                    # Skip this model for as long as Google asks (until tomorrow for a daily quota).
                    _cool(model, max(delay, 60.0), "daily" if daily else "rate")
                    if not last:
                        log.warning("%s %s; trying %s", model, "out of daily quota" if daily else "rate limited",
                                    chain[index + 1])
                        break
                    if daily:
                        wait_all = _daily_quota_wait()
                        raise AIBusy(QUOTA_MESSAGE.format(hours=_hours(wait_all if wait_all else delay))) from e
                    if delay > MAX_RETRY_WAIT_SECONDS:
                        raise AIBusy(BUSY_MESSAGE) from e
                if code == 429 and rate_limited == 0:
                    rate_limited += 1
                    wait = min(_retry_delay_seconds(e), MAX_RETRY_WAIT_SECONDS)
                    log.warning("%s rate limited; retrying once in %.1fs", model, wait)
                    time.sleep(wait)
                    continue
                if code in (500, 503) and overloaded < len(OVERLOAD_BACKOFF_SECONDS):
                    wait = OVERLOAD_BACKOFF_SECONDS[overloaded]
                    overloaded += 1
                    log.warning("%s returned %s; retrying in %.1fs", model, code, wait)
                    time.sleep(wait)
                    continue
                if code in (429, 500, 503, 504) or code == 404:
                    if code == 404:
                        log.error("Model %s was not found; check GEMINI_MODEL / GEMINI_FALLBACK_MODELS", model)
                    _cool(model, NOT_FOUND_COOLDOWN_SECONDS if code == 404 else COOLDOWN_SECONDS)
                    if not last:
                        log.warning("%s unavailable (%s); trying %s", model, code, chain[index + 1])
                        break
                    if code == 404:
                        raise AIFailed(f"The AI model '{model}' was not found. Check GEMINI_MODEL.") from e
                    raise AIBusy(BUSY_MESSAGE) from e
                if code is not None and code >= 500:
                    raise AIFailed("The AI service is having problems right now. Try again shortly.") from e
                raise AIFailed(f"The AI request failed ({code}): {message}") from e
            except AIError:
                raise
            except Exception as e:  # network errors and our own timeout
                log.warning("%s call failed (%s)", model, type(e).__name__)
                _cool(model, COOLDOWN_SECONDS)
                if not last:
                    break
                raise AIFailed(f"Could not reach the AI service ({type(e).__name__}).") from e
    raise AIBusy(BUSY_MESSAGE)

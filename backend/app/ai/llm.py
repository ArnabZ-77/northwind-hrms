"""Every call to an LLM provider goes through this file, so providers are added
or swapped here and nowhere else. Two providers are supported:

- Gemini (Google), through the google-genai SDK.
- Grok (xAI), through its documented Responses API (POST {XAI_BASE_URL}/responses
  with text.format = json_schema), using plain httpx.

The models form one chain, ordered by AI_PROVIDER_ORDER (default "gemini,grok"):
GEMINI_MODEL, GEMINI_FALLBACK_MODELS, then GROK_MODEL, GROK_FALLBACK_MODELS. A
provider without a key is left out. Behaviour the rest of the app relies on:

- No key at all        -> is_enabled() is False; generate_json raises AIDisabled (HTTP 503).
- Rate limited (429)   -> the next model at once; the last model retries once after the wait asked for.
- Overloaded (500/503) -> one quick retry, then the next model.
- Timed out (504)      -> the next model straight away.
- Model not found      -> the next model (logged; check the model settings).
- Daily quota used up  -> that model is skipped until the provider's reset; when every model is
                          out, the reply is immediate and costs no call.
- Every model failed   -> AIBusy: "The AI service is busy, try again in a minute."
- Bad key              -> AIFailed with a plain message; nothing outside the AI pages breaks.
- A model that just failed is skipped for a few minutes (circuit breaker).

Why: on 24 Dec 2026 gemini-3.8-flash and 3.7-flash were returning 503/504 while 3.6
and 3.5 answered, and then the free tier's 20 requests per day per model ran out
for the whole project. A second provider keeps the assistant working.
"""

import contextvars
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger("northwind.ai")
T = TypeVar("T", bound=BaseModel)

MAX_RETRY_WAIT_SECONDS = 30
OVERLOAD_BACKOFF_SECONDS = (2.0,)
COOLDOWN_SECONDS = 300
NOT_FOUND_COOLDOWN_SECONDS = 3600
DISABLED_MESSAGE = "AI features are off: no API key set."
BUSY_MESSAGE = "The AI service is busy, try again in a minute."
QUOTA_MESSAGE = ("The AI's daily free-tier limit has been used up. It resets in about {hours}. "
                 "An admin can turn on billing for the API key, or add a key for the other provider.")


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


class ProviderError(Exception):
    """A failed call, in the same shape whichever provider it came from."""

    def __init__(self, code: int | None, message: str, retry_after: float | None = None, daily: bool = False):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.daily = daily


@dataclass(frozen=True)
class Model:
    provider: str  # "gemini" | "grok"
    name: str


# --- configuration -----------------------------------------------------------

def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def providers() -> list[str]:
    """Providers that have a key, in AI_PROVIDER_ORDER."""
    s = get_settings()
    keyed = {"gemini": bool(s.gemini_api_key), "grok": bool(s.xai_api_key)}
    order = [p for p in _split(s.ai_provider_order.lower()) if p in keyed]
    order += [p for p in ("gemini", "grok") if p not in order]
    return [p for p in order if keyed[p]]


def is_enabled() -> bool:
    return bool(providers())


def chain() -> list[Model]:
    s = get_settings()
    models: list[Model] = []
    for p in providers():
        names = ([s.gemini_model, *_split(s.gemini_fallback_models)] if p == "gemini"
                 else [s.grok_model, *_split(s.grok_fallback_models)])
        models += [Model(p, n) for n in dict.fromkeys(names)]
    return models


def model_chain() -> list[str]:
    return [m.name for m in chain()]


def model_name() -> str:
    """The first model in the chain. Cache keys use this, so a fallback answer is reused too."""
    c = chain()
    return c[0].name if c else get_settings().gemini_model


_model_used: contextvars.ContextVar[str | None] = contextvars.ContextVar("model_used", default=None)


def model_used() -> str:
    """The model that produced the last successful reply in this request."""
    return _model_used.get() or model_name()


# --- circuit breaker ---------------------------------------------------------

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


def _ordered_chain() -> list[Model]:
    """Models not cooling down first (in configured order), then cooling ones (soonest back first)."""
    now = time.monotonic()
    with _cooldown_lock:
        cooling = {m: t for m, (t, _) in _cooldown.items() if t > now}
    models = chain()
    ready = [m for m in models if m.name not in cooling]
    return ready + sorted((m for m in models if m.name in cooling), key=lambda m: cooling[m.name])


def _daily_quota_wait() -> float | None:
    """Seconds until the first model comes back, if every model has used its daily quota."""
    now = time.monotonic()
    with _cooldown_lock:
        states = [_cooldown.get(m.name) for m in chain()]
    if states and all(st and st[1] == "daily" and st[0] > now for st in states):
        return min(st[0] for st in states) - now
    return None


def _hours(seconds: float) -> str:
    h = round(seconds / 3600)
    return f"{h} hours" if h >= 2 else ("1 hour" if seconds >= 1800 else f"{max(int(seconds // 60), 1)} minutes")


# --- Gemini ------------------------------------------------------------------

_client = None
_client_key: tuple | None = None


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
                retry_options=types.HttpRetryOptions(attempts=1),  # retries are decided here
            ),
        )
        _client_key = key
    return _client


def _gemini_details(err) -> str:
    return json.dumps(getattr(err, "details", None) or getattr(err, "response_json", None) or {}, default=str)


def _retry_delay_seconds(err) -> float:
    """Google puts the wait in a RetryInfo detail, e.g. {"retryDelay": "17s"}."""
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', _gemini_details(err))
    return float(m.group(1)) if m else 10.0


def _parse(text: str, schema: type[T]) -> T:
    try:
        return schema.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise AIFailed(f"The AI returned a reply in an unexpected format ({type(e).__name__}).") from e


def _call_gemini(model: str, system: str, user: str, schema: type[T]) -> T:
    from google.genai import errors, types

    try:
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
    except errors.APIError as e:
        code = getattr(e, "code", None)
        message = getattr(e, "message", "") or str(e)
        if code in (400, 401, 403) and "API key" in message:
            raise AIFailed("The Gemini service rejected the API key. Check GEMINI_API_KEY.") from e
        raise ProviderError(code, message, _retry_delay_seconds(e) if code == 429 else None,
                            daily=code == 429 and "PerDay" in _gemini_details(e)) from e
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    return _parse(response.text or "", schema)


# --- Grok (xAI) --------------------------------------------------------------

def strict_schema(schema: type[BaseModel]) -> dict:
    """JSON Schema for xAI structured outputs: every object closed, every property required."""
    def close(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for v in node.values():
                close(v)
        elif isinstance(node, list):
            for v in node:
                close(v)
        return node
    return close(schema.model_json_schema())


def _grok_text(data: dict) -> str:
    """Responses API: the message item's output_text content (or the output_text shortcut)."""
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    return part.get("text", "")
    raise AIFailed("The AI returned a reply in an unexpected format (no output text).")


def _call_grok(model: str, system: str, user: str, schema: type[T]) -> T:
    import httpx

    s = get_settings()
    body = {
        "model": model,
        "input": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "text": {"format": {"type": "json_schema", "name": schema.__name__, "schema": strict_schema(schema),
                            "strict": True}},
        "store": False,
    }
    r = httpx.post(f"{s.xai_base_url.rstrip('/')}/responses", json=body, timeout=s.gemini_timeout_seconds,
                   headers={"Authorization": f"Bearer {s.xai_api_key}", "Content-Type": "application/json"})
    if r.status_code >= 400:
        try:
            err = r.json()
            inner = err.get("error")
            message = (inner if isinstance(inner, str) else (inner or {}).get("message")) or err.get("message") or r.text
        except ValueError:
            message = r.text
        message = str(message)[:300]
        if r.status_code == 401 or (r.status_code == 400 and "key" in message.lower()):
            raise AIFailed("The Grok service rejected the API key. Check XAI_API_KEY.")
        if r.status_code == 403:
            # e.g. "Your newly created team doesn't have any credits or licenses yet" (seen for real):
            # the key is fine but the account cannot be used, so treat it like an unavailable model.
            raise ProviderError(403, f"Grok account cannot be used: {message}")
        retry_after = None
        if r.headers.get("retry-after", "").replace(".", "", 1).isdigit():
            retry_after = float(r.headers["retry-after"])
        raise ProviderError(r.status_code, message, retry_after if r.status_code == 429 else None)
    return _parse(_grok_text(r.json()), schema)


_CALLERS = {"gemini": _call_gemini, "grok": _call_grok}


# --- the one entry point -----------------------------------------------------

def generate_json(system: str, user: str, schema: type[T]) -> T:
    if not is_enabled():
        raise AIDisabled(DISABLED_MESSAGE)
    _model_used.set(None)
    wait_all = _daily_quota_wait()
    if wait_all is not None:
        raise AIBusy(QUOTA_MESSAGE.format(hours=_hours(wait_all)))  # every model is out: spend nothing
    models = _ordered_chain()
    for index, model in enumerate(models):
        last = index == len(models) - 1
        nxt = None if last else models[index + 1].name
        rate_limited = overloaded = 0
        while True:
            try:
                result = _CALLERS[model.provider](model.name, system, user, schema)
                _model_used.set(model.name)
                _warm(model.name)
                if index:
                    log.warning("Answered by fallback model %s (%s)", model.name, model.provider)
                return result
            except ProviderError as e:
                code = e.code
                if code == 429:
                    delay = e.retry_after if e.retry_after is not None else 10.0
                    _cool(model.name, max(delay, 60.0), "daily" if e.daily else "rate")
                    if not last:
                        log.warning("%s %s; trying %s", model.name,
                                    "out of daily quota" if e.daily else "rate limited", nxt)
                        break
                    if e.daily:
                        wait_all = _daily_quota_wait()
                        raise AIBusy(QUOTA_MESSAGE.format(hours=_hours(wait_all if wait_all else delay))) from e
                    if delay > MAX_RETRY_WAIT_SECONDS or rate_limited:
                        raise AIBusy(BUSY_MESSAGE) from e
                    rate_limited += 1
                    log.warning("%s rate limited; retrying once in %.1fs", model.name, delay)
                    time.sleep(delay)
                    continue
                if code in (500, 503) and overloaded < len(OVERLOAD_BACKOFF_SECONDS):
                    wait = OVERLOAD_BACKOFF_SECONDS[overloaded]
                    overloaded += 1
                    log.warning("%s returned %s; retrying in %.1fs", model.name, code, wait)
                    time.sleep(wait)
                    continue
                if code in (500, 503, 504, 404, 403):
                    if code in (403, 404):
                        log.error("%s cannot be used (%s): %s", model.name, code, e.message)
                    _cool(model.name, NOT_FOUND_COOLDOWN_SECONDS if code in (403, 404) else COOLDOWN_SECONDS)
                    if not last:
                        log.warning("%s unavailable (%s); trying %s", model.name, code, nxt)
                        break
                    if code == 403:
                        raise AIFailed(e.message[:300]) from e
                    if code == 404:
                        raise AIFailed(f"The AI model '{model.name}' was not found. Check the model settings.") from e
                    raise AIBusy(BUSY_MESSAGE) from e
                if code is not None and code >= 500:
                    raise AIFailed("The AI service is having problems right now. Try again shortly.") from e
                raise AIFailed(f"The AI request failed ({code}): {e.message}") from e
            except AIError:
                raise
            except Exception as e:  # network errors and our own timeout
                log.warning("%s call failed (%s)", model.name, type(e).__name__)
                _cool(model.name, COOLDOWN_SECONDS)
                if not last:
                    break
                raise AIFailed(f"Could not reach the AI service ({type(e).__name__}).") from e
    raise AIBusy(BUSY_MESSAGE)

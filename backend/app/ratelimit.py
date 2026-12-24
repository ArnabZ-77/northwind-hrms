"""Small in-memory sliding-window rate limiter.

Used for login attempts (password guessing) and the LLM endpoints (cost and
the provider's own quota). It lives in process memory, which is right for the
single container this app runs as; several instances would need Redis or the
database instead.
"""

import threading
import time
from collections import defaultdict, deque

from app.errors import AppError


class TooManyRequests(AppError):
    status_code = 429


class SlidingWindow:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window:
            q.popleft()

    def check(self, key: str, message: str) -> None:
        """Raise 429 if `key` has already used its allowance; does not record a hit."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._trim(q, now)
            if len(q) >= self.limit:
                wait = int(q[0] + self.window - now) + 1
                raise TooManyRequests(f"{message} Try again in {max(wait // 60, 1)} minute(s)."
                                      if wait >= 60 else f"{message} Try again in {wait} seconds.")

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._trim(q, now)
            q.append(now)

    def take(self, key: str, message: str) -> None:
        self.check(key, message)
        self.hit(key)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


# Failed logins: 8 per email and 30 per IP address in 15 minutes.
login_failures_by_email = SlidingWindow(8, 15 * 60)
login_failures_by_ip = SlidingWindow(30, 15 * 60)
# LLM calls: 20 policy questions per person per 5 minutes; 6 screening/extraction runs per 10 minutes.
policy_questions = SlidingWindow(20, 5 * 60)
screening_runs = SlidingWindow(6, 10 * 60)

ALL = (login_failures_by_email, login_failures_by_ip, policy_questions, screening_runs)


def reset_all() -> None:
    for limiter in ALL:
        limiter.reset()

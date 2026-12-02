"""Fixed-window request limits for sensitive endpoints, keyed by client address and route.

The counters live in this process. Each replica enforces its own limit, so a shared store
(Redis) is needed before limits are exact across a scaled-out deployment.
"""

import threading
import time
from collections import defaultdict

from fastapi import HTTPException, Request, status

from app.config import settings

_lock = threading.Lock()
_windows: dict[tuple[str, str], tuple[float, int]] = defaultdict(lambda: (0.0, 0))


def reset_rate_limits() -> None:
    with _lock:
        _windows.clear()


def check_rate_limit(name: str, limit: int, window_seconds: int, request: Request) -> None:
    """Count this request against the caller's window and refuse it once the limit is reached."""
    if not settings.RATE_LIMIT_ENABLED:
        return
    client = request.client.host if request.client else "unknown"
    key = (name, client)
    now = time.monotonic()
    with _lock:
        started, count = _windows[key]
        if now - started >= window_seconds:
            started, count = now, 0
        count += 1
        _windows[key] = (started, count)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait and try again.",
            headers={"Retry-After": str(window_seconds)},
        )


def limit(name: str, per: int, window_seconds: int = 60):
    """A FastAPI dependency that applies the limit to the route it is attached to."""

    def dependency(request: Request) -> None:
        check_rate_limit(name, per, window_seconds, request)

    return dependency

"""Small in-process sliding-window rate limiter.

Suitable for a single instance and for local development. In production put this
behind Redis (the interface is intentionally tiny so it can be swapped).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import get_settings
from app.core.deps import client_ip

settings = get_settings()
_hits: dict[str, deque[float]] = defaultdict(deque)
_last_prune: float = 0.0
_EXEMPT = ("/health", "/api/v1/health", "/docs", "/openapi.json", "/redoc")


def _prune(now: float) -> None:
    global _last_prune
    if now - _last_prune < 60:
        return
    _last_prune = now
    stale = [k for k, dq in _hits.items() if not dq or now - dq[-1] > 60]
    for k in stale:
        del _hits[k]


def _allow(key: str, limit: int) -> bool:
    now = time.monotonic()
    _prune(now)
    window = _hits[key]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= limit:
        return False
    window.append(now)
    return True


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path.rstrip("/") or "/"
        if any(path.startswith(p) for p in _EXEMPT) or request.method == "OPTIONS":
            return await call_next(request)

        is_auth = path.endswith(
            ("/auth/login", "/auth/register", "/auth/refresh", "/auth/change-password", "/auth/forgot-password")
        )
        limit = settings.auth_rate_limit_per_minute if is_auth else settings.rate_limit_per_minute
        key = f"{client_ip(request)}:{'auth' if is_auth else 'api'}"

        if not _allow(key, limit):
            return JSONResponse(
                status_code=429,
                content={"error": {"code": "rate_limited",
                                   "message": "Too many requests. Please retry in a minute.",
                                   "details": {"limit_per_minute": limit}}},
                headers={"Retry-After": "60"},
            )
        return await call_next(request)

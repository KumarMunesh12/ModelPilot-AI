from __future__ import annotations

import hmac
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)


class RateLimiter:
    """Simple in-memory sliding-window rate limiter (requests per 60 seconds)."""

    def __init__(self, max_requests_per_minute: int = 60) -> None:
        self._max_requests = max_requests_per_minute
        self._windows: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client_key: str) -> None:
        now = time.monotonic()
        cutoff = now - 60.0
        bucket = self._windows[client_key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            raise HTTPException(
                status_code=429,
                detail={
                    "error": {
                        "message": "ModelPilot rate limit exceeded. Please retry shortly.",
                        "type": "rate_limit_error",
                        "code": "rate_limit_exceeded",
                    }
                },
            )
        bucket.append(now)

    def reset(self) -> None:
        self._windows.clear()


_default_rate_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    global _default_rate_limiter
    if _default_rate_limiter is None:
        settings = get_settings()
        _default_rate_limiter = RateLimiter(
            max_requests_per_minute=settings.rate_limit_requests_per_minute
        )
    return _default_rate_limiter


def verify_modelpilot_api_key(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> str:
    """Authenticate connected coding agents using MODELPILOT_API_KEY (never GEMINI_API_KEY)."""
    configured_key = (settings.modelpilot_api_key or "").strip()
    key_is_set = bool(configured_key and configured_key != "your_modelpilot_api_key")

    client_host = request.client.host if request.client else "unknown"

    if key_is_set:
        if credentials is None or not credentials.credentials:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": {
                        "message": "Missing Authorization Bearer token. Provide your MODELPILOT_API_KEY.",
                        "type": "authentication_error",
                        "code": "missing_api_key",
                    }
                },
            )
        provided = credentials.credentials.strip()
        if not hmac.compare_digest(provided, configured_key):
            raise HTTPException(
                status_code=401,
                detail={
                    "error": {
                        "message": "Invalid ModelPilot API key.",
                        "type": "authentication_error",
                        "code": "invalid_api_key",
                    }
                },
            )
        rate_key = f"key:{client_host}"
    else:
        # In local dev without MODELPILOT_API_KEY configured, still rate-limit by client host
        rate_key = f"dev:{client_host}"

    limiter.check(rate_key)
    return rate_key


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject HTTP requests whose body exceeds MAX_REQUEST_BODY_BYTES."""

    def __init__(self, app, max_body_bytes: int) -> None:
        super().__init__(app)
        self._max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._max_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "message": f"Request body exceeds limit of {self._max_body_bytes} bytes.",
                                "type": "invalid_request_error",
                                "code": "request_too_large",
                            }
                        },
                    )
            except ValueError:
                pass
        return await call_next(request)

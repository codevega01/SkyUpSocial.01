import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Small single-process guard; the pilot proxy should add edge-level limits too."""

    limits = {
        ("POST", "/api/workspace/accept-invite"): (10, 600),
        ("POST", "/api/auth/login"): (20, 600),
        ("POST", "/api/auth/register"): (5, 3600),
        ("POST", "/api/media/upload"): (30, 600),
        ("POST", "/api/posts"): (60, 600),
    }

    def __init__(self, app):
        super().__init__(app)
        self.events: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        limit = self.limits.get((request.method, request.url.path))
        if limit:
            count, window = limit
            now = time.monotonic()
            key = (
                request.client.host if request.client else "unknown",
                f"{request.method}:{request.url.path}",
            )
            events = self.events[key]
            while events and events[0] <= now - window:
                events.popleft()
            if len(events) >= count:
                retry_after = max(1, int(window - (now - events[0])))
                return JSONResponse(
                    {"detail": "Too many requests. Try again later."},
                    status_code=429,
                    headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
                )
            events.append(now)
            if len(self.events) > 10_000:
                self.events = defaultdict(
                    deque,
                    {
                        bucket: times
                        for bucket, times in self.events.items()
                        if times and times[-1] > now - 3600
                    },
                )

        response = await call_next(request)
        if request.url.path.startswith("/api/auth/"):
            response.headers["Cache-Control"] = "no-store"
        return response

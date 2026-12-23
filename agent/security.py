"""Who may call the API, how often, and how much they may send.

Authentication: the X-API-Key header must match a key in AGENT_API_KEYS.
There is one permission level, so every valid key may do everything (no authorization step yet).
"""
import hashlib
import hmac
import math
import os
import time
from collections import deque

from fastapi import HTTPException, Security
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "10"))
WINDOW_SECONDS = 60
MAX_BODY_BYTES = 16_384   # well above a 2,000 character question, even with JSON escapes

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def load_keys() -> list[str]:
    """Keys from AGENT_API_KEYS, separated by commas. Read per request, so nothing is cached at import."""
    return [k.strip() for k in os.getenv("AGENT_API_KEYS", "").split(",") if k.strip()]


def is_valid(key: str, valid_keys: list[str]) -> bool:
    """Compare against every key in constant time, so timing doesn't reveal how much of a guess matched."""
    matches = [hmac.compare_digest(key.encode(), valid.encode()) for valid in valid_keys]
    return any(matches)


class RateLimiter:
    """Sliding window: at most `limit` requests per key in any `window` seconds.

    The counts live in this process. More than one worker or container needs a shared store such as Redis.
    """

    def __init__(self, limit: int, window: float, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.requests: dict[str, deque[float]] = {}

    def retry_after(self, key: str) -> float:
        """Record a request. Returns 0 if it is allowed, or the seconds to wait if it isn't."""
        now = self.clock()
        name = hashlib.sha256(key.encode()).hexdigest()   # don't keep the raw key around
        times = self.requests.setdefault(name, deque())
        while times and now - times[0] >= self.window:
            times.popleft()
        if len(times) >= self.limit:
            return self.window - (now - times[0])
        times.append(now)
        return 0.0


limiter = RateLimiter(RATE_LIMIT, WINDOW_SECONDS)


async def require_api_key(key: str | None = Security(api_key_header)) -> None:
    """Dependency for protected routes: 503 if no key is set up, 401 for a bad key, 429 when over the limit."""
    keys = load_keys()
    if not keys:   # fail closed: a missing setting must not open the API
        raise HTTPException(503, "The API has no keys set up. Set AGENT_API_KEYS.")
    if not key or not is_valid(key, keys):
        raise HTTPException(401, "Missing or wrong API key. Send it in the X-API-Key header.")
    wait = limiter.retry_after(key)
    if wait > 0:
        raise HTTPException(429, "Too many requests. Try again later.",
                            headers={"Retry-After": str(math.ceil(wait))})


class BodySizeLimit:
    """Reject big bodies from their Content-Length header, before anything is read into memory.

    FastAPI reads the body before it checks the key, so a limit on the question field alone would let
    anyone send a huge request. The server never reads more than the declared Content-Length.
    """

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            length = headers.get(b"content-length", b"0")
            if b"transfer-encoding" in headers:   # chunked: the size isn't known up front
                return await JSONResponse({"detail": "Send a Content-Length header."}, 411)(scope, receive, send)
            if not length.isdigit() or int(length) > self.max_bytes:
                return await JSONResponse({"detail": f"Request body is over {self.max_bytes} bytes."}, 413)(
                    scope, receive, send)
        await self.app(scope, receive, send)

"""API security for the agent: who may call it, how often, and how much they may send.

Settings (environment variables, kept in the git-ignored infra/.env):
    API_KEYS               comma-separated keys, one per client
    RATE_LIMIT_PER_MINUTE  requests each key may make per minute (default 10)
"""
import hashlib
import hmac
import math
import os
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

MAX_BODY_BYTES = 16_000
WINDOW_SECONDS = 60

# auto_error=False: we send our own 401. This also adds the "Authorize" button to /docs.
_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _configured_keys() -> list[str]:
    return [k.strip() for k in os.getenv("API_KEYS", "").split(",") if k.strip()]


class RateLimiter:
    """Sliding window: remember each client's recent request times, refuse when there are too many.

    Lives in this process's memory: a restart clears it, and two workers would each keep
    their own count. Several workers would need a shared store such as Redis.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()  # FastAPI runs sync code in several threads
        self._seen: dict[str, deque] = {}

    def retry_after(self, client: str, limit: int) -> int:
        """0 if the request may go ahead, otherwise the seconds to wait."""
        with self._lock:
            now = self._clock()
            times = self._seen.setdefault(client, deque())
            while times and now - times[0] >= WINDOW_SECONDS:
                times.popleft()
            if len(times) >= limit:
                return max(1, math.ceil(WINDOW_SECONDS - (now - times[0])))
            times.append(now)
            return 0


limiter = RateLimiter()


def require_api_key(sent: str | None = Depends(_header)) -> str:
    """401 without a valid key. Returns a short client id that is safe to log, never the key."""
    keys = _configured_keys()
    if not keys:  # fail closed: a forgotten setting must not open the API to everyone
        raise HTTPException(503, "No API keys are configured on the server: set API_KEYS.")
    # compare_digest takes the same time wherever the first difference is, so response
    # times don't help an attacker guess a key. Check every key, don't stop at a match.
    matches = [hmac.compare_digest((sent or "").encode(), key.encode()) for key in keys]
    if not any(matches):
        raise HTTPException(401, "Missing or invalid API key.", headers={"WWW-Authenticate": "ApiKey"})
    return hashlib.sha256(sent.encode()).hexdigest()[:12]


def rate_limit(client: str = Depends(require_api_key)) -> str:
    """429 when this key has used up its requests. Runs after the key check."""
    wait = limiter.retry_after(client, int(os.getenv("RATE_LIMIT_PER_MINUTE", "10")))
    if wait:
        raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(wait)})
    return client


async def limit_body_size(request: Request, call_next):
    """Refuse a large body by its declared size, before reading it into memory."""
    if request.method in {"POST", "PUT", "PATCH"}:
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return JSONResponse({"detail": "Content-Length is required."}, status_code=411)
        if int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": f"Body is larger than {MAX_BODY_BYTES} bytes."}, status_code=413)
    return await call_next(request)

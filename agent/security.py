"""API key check and per-key rate limit for the routes that run the agent.

API_KEYS is a comma-separated list, one key per caller, kept in infra/.env (ignored by Git).
"""
import hmac
import os
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException

WINDOW_SECONDS = 60

# key -> times of its requests in the last minute. In memory, so it is per process and resets on restart.
_requests: dict[str, deque] = defaultdict(deque)


def _valid_keys() -> list[str]:
    return [key.strip() for key in os.getenv("API_KEYS", "").split(",") if key.strip()]


def _check_rate(key: str) -> None:
    limit = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))
    now = time.monotonic()
    recent = _requests[key]
    while recent and now - recent[0] >= WINDOW_SECONDS:
        recent.popleft()
    if len(recent) >= limit:
        wait = int(WINDOW_SECONDS - (now - recent[0])) + 1
        raise HTTPException(429, "Too many requests. Try again later.", headers={"Retry-After": str(wait)})
    recent.append(now)


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """401 without a valid X-API-Key header, 429 over the limit. Never logs or returns the key."""
    keys = _valid_keys()
    if not keys:  # refuse everyone instead of silently running open
        raise HTTPException(503, "The server has no API_KEYS set. Add one to infra/.env.")
    given = (x_api_key or "").encode()
    # compare_digest takes the same time however much of the key matches, so timing gives nothing away
    match = next((key for key in keys if hmac.compare_digest(given, key.encode())), None)
    if match is None:
        raise HTTPException(401, "Missing or wrong X-API-Key header.")
    _check_rate(match)

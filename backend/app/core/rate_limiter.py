import logging
import time

from fastapi import Request, status

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)

# Atomic fixed-window counter: 1 Redis round-trip, compatible with Redis 7 & Upstash Redis
_RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 1 then
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Use rightmost entry appended by the trusted reverse proxy to prevent client spoofing
        rightmost = forwarded.split(",")[-1].strip()
        if rightmost:
            return rightmost
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_rate_limit(
    bucket: str,
    identifier: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    """Enforce a distributed Redis-backed rate limit. Fails open on Redis errors."""
    settings = get_settings()
    if not settings.ENABLE_RATE_LIMITING or limit <= 0:
        return

    window_id = int(time.time()) // window_seconds
    key = f"rl:{bucket}:{identifier}:{window_id}"

    try:
        redis = get_redis()
        result = await redis.eval(_RATE_LIMIT_LUA, 1, key, str(window_seconds))
        current = int(result[0])
        ttl = max(1, int(result[1]))
    except Exception as exc:
        logger.warning("Rate limiter Redis error (failing open) for %s: %s", bucket, exc)
        return

    if current > limit:
        raise AppError(
            code="RATE_LIMIT_EXCEEDED",
            message=f"Rate limit exceeded for {bucket}. Retry after {ttl} seconds.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={
                "Retry-After": str(ttl),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

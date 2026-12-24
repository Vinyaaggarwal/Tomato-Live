import redis.asyncio as aioredis

from app.core.config import get_settings
from app.core.inmemory_redis import InMemoryRedis

_redis_client: aioredis.Redis | InMemoryRedis | None = None


def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        if settings.REDIS_URL.startswith("memory://"):
            _redis_client = InMemoryRedis()
        else:
            _redis_client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
            )
    return _redis_client  # type: ignore[return-value]


def set_redis_client(client: aioredis.Redis | None) -> None:
    global _redis_client
    _redis_client = client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None

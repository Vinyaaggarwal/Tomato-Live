import os
import uuid

import pytest
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base
from app.core.rate_limiter import _RATE_LIMIT_LUA
from app.core.security import hash_password
from app.models.user import User, UserRole

TEST_PG_URL = os.getenv("TEST_POSTGRES_URL")
TEST_REDIS_URL = os.getenv("TEST_REDIS_URL")


@pytest.mark.asyncio
@pytest.mark.skipif(
    not TEST_PG_URL or not TEST_REDIS_URL,
    reason="Set TEST_POSTGRES_URL and TEST_REDIS_URL to run real PostgreSQL + Redis integration tests",
)
async def test_real_postgres_and_redis_connectivity() -> None:
    engine = create_async_engine(TEST_PG_URL)  # type: ignore[arg-type]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        u = User(
            email=f"pg_int_{uuid.uuid4().hex[:8]}@tomato.live",
            password_hash=hash_password("pass1234"),
            full_name="PG Integration",
            role=UserRole.CUSTOMER,
        )
        db.add(u)
        await db.commit()

    r = aioredis.from_url(TEST_REDIS_URL, decode_responses=True)  # type: ignore[arg-type]
    assert await r.ping() is True
    key = f"rl:test:{uuid.uuid4().hex[:8]}"
    res1 = await r.eval(_RATE_LIMIT_LUA, 1, key, "60")
    res2 = await r.eval(_RATE_LIMIT_LUA, 1, key, "60")
    assert int(res1[0]) == 1 and int(res2[0]) == 2 and int(res2[1]) >= 1
    await r.delete(key)
    await r.aclose()
    await engine.dispose()

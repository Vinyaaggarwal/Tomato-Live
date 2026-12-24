import asyncio
import logging
import signal

import redis.asyncio as aioredis

from app.core.database import dispose_engine, get_session_factory
from app.core.logging import setup_logging
from app.core.redis_client import close_redis, get_redis
from app.services.dispatch_service import (
    DISPATCH_GROUP_NAME,
    DISPATCH_STREAM_KEY,
    expire_stale_offers,
    process_dispatch_for_order,
    publish_pending_outbox_events,
    recover_pending_dispatch_jobs,
)

logger = logging.getLogger(__name__)


async def ensure_consumer_group(redis: aioredis.Redis) -> None:
    try:
        await redis.xgroup_create(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def run_worker_cycle(redis: aioredis.Redis) -> None:
    session_factory = get_session_factory()

    # 1. Publish any unpublished outbox events
    async with session_factory() as db:
        await publish_pending_outbox_events(db, redis)

    # 2. Consume messages from Redis Stream
    try:
        messages = await redis.xreadgroup(
            groupname=DISPATCH_GROUP_NAME,
            consumername="worker-1",
            streams={DISPATCH_STREAM_KEY: ">"},
            count=20,
            block=1000,
        )
    except Exception as exc:
        logger.warning("Stream read error: %s", exc)
        messages = []

    for _, entries in messages:
        for msg_id, fields in entries:
            order_id = fields.get("order_id")
            if order_id:
                async with session_factory() as db:
                    await process_dispatch_for_order(db, redis, order_id)
            await redis.xack(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, msg_id)

    # 3. Expire timed-out offers and recover pending jobs
    async with session_factory() as db:
        await expire_stale_offers(db, redis)
    async with session_factory() as db:
        await recover_pending_dispatch_jobs(db, redis)


async def main() -> None:
    setup_logging()
    redis = get_redis()
    await ensure_consumer_group(redis)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    logger.info("Tomato Live dispatch worker started")
    try:
        while not stop_event.is_set():
            try:
                await run_worker_cycle(redis)
            except Exception:
                logger.exception("Error in dispatch worker cycle")
            await asyncio.sleep(0.5)
    finally:
        logger.info("Shutting down dispatch worker gracefully")
        await close_redis()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

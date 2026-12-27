import asyncio
import logging
import signal

import redis.asyncio as aioredis
from sqlalchemy import text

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
from app.services.surge_service import prioritize_order_ids_by_surge

logger = logging.getLogger(__name__)


async def wait_for_dependencies_and_schema(
    redis: aioredis.Redis,
    max_attempts: int = 60,
    delay_seconds: float = 1.0,
) -> None:
    """Block worker startup until PostgreSQL, Alembic schema tables, and Redis are all ready."""
    session_factory = get_session_factory()
    for attempt in range(1, max_attempts + 1):
        try:
            if hasattr(redis, "ping"):
                await redis.ping()
            async with session_factory() as db:
                await db.execute(text("SELECT 1 FROM outbox_events LIMIT 1"))
                await db.execute(text("SELECT 1 FROM dispatch_jobs LIMIT 1"))
                await db.execute(text("SELECT 1 FROM rider_offers LIMIT 1"))
            logger.info("Dependencies and database schema verified ready on attempt %d", attempt)
            return
        except Exception as exc:
            logger.info(
                "Waiting for database schema / Redis readiness (attempt %d/%d): %s",
                attempt,
                max_attempts,
                exc.__class__.__name__,
            )
            await asyncio.sleep(delay_seconds)
    raise RuntimeError("Database schema or Redis did not become ready in time")


async def ensure_consumer_group(redis: aioredis.Redis) -> None:
    try:
        await redis.xgroup_create(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def run_worker_cycle(redis: aioredis.Redis, include_reclaim: bool = True) -> int:
    """Execute one dispatch cycle. Returns number of messages/events processed."""
    session_factory = get_session_factory()
    work_done = 0

    # 1. Publish any unpublished outbox events
    async with session_factory() as db:
        work_done += await publish_pending_outbox_events(db, redis)

    # 2. Reclaim any pending (un-ACKed) messages from crashed workers via XAUTOCLAIM
    reclaimed_entries = []
    if include_reclaim:
        try:
            reclaimed = await redis.xautoclaim(
                name=DISPATCH_STREAM_KEY,
                groupname=DISPATCH_GROUP_NAME,
                consumername="worker-1",
                min_idle_time=5000,
                start_id="0-0",
                count=50,
            )
            reclaimed_entries = reclaimed[1] if len(reclaimed) > 1 else []
        except Exception as exc:
            logger.debug("XAUTOCLAIM skipped: %s", exc)
            reclaimed_entries = []

    for msg_id, fields in reclaimed_entries:
        order_id = fields.get("order_id")
        if order_id:
            async with session_factory() as db:
                await process_dispatch_for_order(db, redis, order_id)
                work_done += 1
        await redis.xack(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, msg_id)

    # 3. Consume new messages from Redis Stream (drain up to 100 per cycle)
    try:
        messages = await redis.xreadgroup(
            groupname=DISPATCH_GROUP_NAME,
            consumername="worker-1",
            streams={DISPATCH_STREAM_KEY: ">"},
            count=100,
            block=150,
        )
    except Exception as exc:
        logger.warning("Stream read error: %s", exc)
        messages = []

    stream_items: list[tuple[str, str]] = []
    for _, entries in messages:
        for msg_id, fields in entries:
            order_id = fields.get("order_id")
            if order_id:
                stream_items.append((msg_id, order_id))
            else:
                await redis.xack(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, msg_id)

    if stream_items:
        async with session_factory() as db:
            ordered_ids = await prioritize_order_ids_by_surge(db, [oid for _, oid in stream_items])
        msg_by_order = {oid: mid for mid, oid in stream_items}
        for oid in ordered_ids:
            async with session_factory() as db:
                await process_dispatch_for_order(db, redis, oid)
                work_done += 1
            if oid in msg_by_order:
                await redis.xack(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, msg_by_order[oid])
        for mid, _ in stream_items:
            await redis.xack(DISPATCH_STREAM_KEY, DISPATCH_GROUP_NAME, mid)

    # 4. Expire timed-out offers and recover pending jobs
    async with session_factory() as db:
        work_done += await expire_stale_offers(db, redis)
    async with session_factory() as db:
        work_done += await recover_pending_dispatch_jobs(db, redis)

    return work_done


async def main() -> None:
    setup_logging()
    redis = get_redis()
    await wait_for_dependencies_and_schema(redis)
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
                work_done = await run_worker_cycle(redis)
            except Exception:
                logger.exception("Error in dispatch worker cycle")
                work_done = 0
            await asyncio.sleep(0.05 if work_done > 0 else 0.2)
    finally:
        logger.info("Shutting down dispatch worker gracefully")
        await close_redis()
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())

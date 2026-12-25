import json
import time

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.rider import Rider

RIDERS_GEO_KEY = "riders:geo"
RIDER_META_PREFIX = "rider:meta:"
TRACK_CHANNEL_PREFIX = "track:order:"


async def update_rider_location(
    redis: aioredis.Redis,
    db: AsyncSession,
    rider: Rider,
    lat: float,
    lng: float,
) -> int:
    """Ingest rider coordinates into Redis GEO + metadata hash without writing every ping to Postgres."""
    now_ts = int(time.time())
    settings = get_settings()
    ttl = settings.RIDER_OFFLINE_SECONDS * 2

    pipe = redis.pipeline()
    pipe.geoadd(RIDERS_GEO_KEY, (lng, lat, rider.id))
    meta_key = f"{RIDER_META_PREFIX}{rider.id}"
    pipe.hset(
        meta_key,
        mapping={
            "lat": str(lat),
            "lng": str(lng),
            "last_seen_at": str(now_ts),
            "is_online": "1",
            "capacity": str(rider.capacity),
            "active_assignments_count": str(rider.active_assignments_count),
        },
    )
    pipe.expire(meta_key, ttl)
    await pipe.execute()

    # Publish real-time location update for any active orders assigned to this rider
    active_orders = (
        await db.execute(
            select(Order).where(
                Order.assigned_rider_id == rider.id,
                Order.status.in_([OrderStatus.READY, OrderStatus.PICKED_UP]),
            )
        )
    ).scalars().all()

    for order in active_orders:
        event = json.dumps({
            "type": "location_update",
            "order_id": order.id,
            "status": order.status.value,
            "rider_id": rider.id,
            "rider_lat": lat,
            "rider_lng": lng,
            "timestamp": now_ts,
        })
        await redis.publish(f"{TRACK_CHANNEL_PREFIX}{order.id}", event)

    return now_ts


async def find_nearby_online_riders(
    redis: aioredis.Redis,
    lat: float,
    lng: float,
    radius_km: float,
) -> list[tuple[str, float]]:
    """Return list of (rider_id, distance_km) sorted nearest-first, excluding offline (>60s) riders."""
    settings = get_settings()
    now_ts = int(time.time())
    raw_results = await redis.geosearch(
        RIDERS_GEO_KEY,
        longitude=lng,
        latitude=lat,
        radius=radius_km,
        unit="km",
        sort="ASC",
        withdist=True,
    )
    eligible: list[tuple[str, float]] = []
    stale_ids: list[str] = []
    for member, dist_km in raw_results:
        rider_id = member.decode("utf-8") if isinstance(member, bytes) else str(member)
        meta = await redis.hgetall(f"{RIDER_META_PREFIX}{rider_id}")
        if not meta:
            stale_ids.append(rider_id)
            continue
        last_seen = int(meta.get("last_seen_at", "0"))
        if now_ts - last_seen > settings.RIDER_OFFLINE_SECONDS:
            stale_ids.append(rider_id)
            continue
        eligible.append((rider_id, float(dist_km)))
    if stale_ids:
        await redis.zrem(RIDERS_GEO_KEY, *stale_ids)
    return eligible


async def get_rider_live_meta(redis: aioredis.Redis, rider_id: str) -> dict[str, str]:
    settings = get_settings()
    meta = await redis.hgetall(f"{RIDER_META_PREFIX}{rider_id}")
    if not meta:
        return {}
    now_ts = int(time.time())
    last_seen = int(meta.get("last_seen_at", "0"))
    meta["online_now"] = "1" if (now_ts - last_seen) <= settings.RIDER_OFFLINE_SECONDS else "0"
    return meta

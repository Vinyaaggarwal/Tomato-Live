import math
import time
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.restaurant import Restaurant
from app.models.rider import Rider
from app.models.user import User
from app.services.location_service import get_rider_live_meta

ETA_APPROXIMATION_NOTE = (
    "Approximate ETA calculated from Haversine distance, configurable average travel speed, and prep/pickup buffer."
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def calculate_eta_minutes(
    status: OrderStatus,
    rest_lat: float,
    rest_lng: float,
    dest_lat: float,
    dest_lng: float,
    rider_lat: float | None,
    rider_lng: float | None,
    avg_prep_minutes: int | None = None,
) -> float | None:
    settings = get_settings()
    speed_kmh = max(settings.AVERAGE_RIDER_SPEED_KMH, 1.0)
    prep_mins = avg_prep_minutes if avg_prep_minutes is not None else settings.DEFAULT_PREP_TIME_MINUTES

    if status in {OrderStatus.DELIVERED, OrderStatus.CANCELLED}:
        return 0.0

    rest_to_dest_mins = (haversine_km(rest_lat, rest_lng, dest_lat, dest_lng) / speed_kmh) * 60.0

    if status in {OrderStatus.PLACED, OrderStatus.ACCEPTED}:
        return round(prep_mins + 3.0 + rest_to_dest_mins, 1)

    if status == OrderStatus.READY:
        if rider_lat is not None and rider_lng is not None:
            rider_to_rest_mins = (haversine_km(rider_lat, rider_lng, rest_lat, rest_lng) / speed_kmh) * 60.0
            return round(rider_to_rest_mins + 3.0 + rest_to_dest_mins, 1)
        return round(5.0 + rest_to_dest_mins, 1)

    if status == OrderStatus.PICKED_UP:
        if rider_lat is not None and rider_lng is not None:
            rider_to_dest_mins = (haversine_km(rider_lat, rider_lng, dest_lat, dest_lng) / speed_kmh) * 60.0
            return round(max(rider_to_dest_mins, 1.0), 1)
        return round(max(rest_to_dest_mins, 1.0), 1)

    return None


async def build_tracking_snapshot(
    db: AsyncSession,
    redis: aioredis.Redis,
    order: Order,
) -> dict[str, Any]:
    restaurant = (
        await db.execute(select(Restaurant).where(Restaurant.id == order.restaurant_id))
    ).scalar_one_or_none()

    rider_name: str | None = None
    rider_lat: float | None = None
    rider_lng: float | None = None
    rider_last_seen: int | None = None

    if order.assigned_rider_id:
        rider = (await db.execute(select(Rider).where(Rider.id == order.assigned_rider_id))).scalar_one_or_none()
        if rider:
            user = (await db.execute(select(User).where(User.id == rider.user_id))).scalar_one_or_none()
            rider_name = user.full_name if user else "Assigned Rider"
            meta = await get_rider_live_meta(redis, rider.id)
            if "lat" in meta and "lng" in meta:
                rider_lat = float(meta["lat"])
                rider_lng = float(meta["lng"])
                rider_last_seen = int(meta.get("last_seen_at", "0")) or None

    rest_lat = restaurant.lat if restaurant else order.delivery_lat
    rest_lng = restaurant.lng if restaurant else order.delivery_lng
    eta_minutes = calculate_eta_minutes(
        status=order.status,
        rest_lat=rest_lat,
        rest_lng=rest_lng,
        dest_lat=order.delivery_lat,
        dest_lng=order.delivery_lng,
        rider_lat=rider_lat,
        rider_lng=rider_lng,
        avg_prep_minutes=restaurant.avg_prep_minutes if restaurant else None,
    )

    return {
        "order_id": order.id,
        "status": order.status.value,
        "assigned_rider_id": order.assigned_rider_id,
        "rider_name": rider_name,
        "rider_lat": rider_lat,
        "rider_lng": rider_lng,
        "rider_last_seen": rider_last_seen,
        "restaurant_name": restaurant.name if restaurant else None,
        "restaurant_lat": rest_lat,
        "restaurant_lng": rest_lng,
        "delivery_lat": order.delivery_lat,
        "delivery_lng": order.delivery_lng,
        "eta_minutes": eta_minutes,
        "eta_note": ETA_APPROXIMATION_NOTE,
        "timestamp": int(time.time()),
    }

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dispatch import Assignment, DispatchJob, DispatchJobStatus, OfferStatus, RiderOffer
from app.models.order import Order, OrderStatus
from app.models.payment import Payment
from app.models.restaurant import Restaurant
from app.models.rider import Rider
from app.models.support import DelayClassification
from app.models.user import User
from app.services.location_service import get_rider_live_meta
from app.services.surge_service import get_surge_metrics


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def get_admin_overview(db: AsyncSession, redis: aioredis.Redis) -> dict[str, Any]:
    orders = (await db.execute(select(Order))).scalars().all()
    riders = (await db.execute(select(Rider))).scalars().all()
    jobs = (await db.execute(select(DispatchJob))).scalars().all()
    delays = (await db.execute(select(DelayClassification))).scalars().all()

    total_orders = len(orders)
    delivered_orders = sum(1 for o in orders if o.status == OrderStatus.DELIVERED)
    cancelled_orders = sum(1 for o in orders if o.status == OrderStatus.CANCELLED)
    active_orders = total_orders - delivered_orders - cancelled_orders

    delivery_times = [
        (_aware(o.delivered_at) - _aware(o.created_at)).total_seconds() / 60.0
        for o in orders
        if o.delivered_at is not None
    ]
    avg_delivery_time = round(sum(delivery_times) / len(delivery_times), 1) if delivery_times else 0.0

    online_riders = 0
    available_riders = 0
    for r in riders:
        meta = await get_rider_live_meta(redis, r.id)
        if meta.get("online_now") == "1":
            online_riders += 1
            if r.active_assignments_count < r.capacity:
                available_riders += 1
    offline_riders = len(riders) - online_riders

    pending_dispatches = sum(
        1 for j in jobs if j.status in {DispatchJobStatus.PENDING, DispatchJobStatus.OFFERED}
    )
    delayed_order_ids = {d.order_id for d in delays if d.reason.value != "UNKNOWN"}

    return {
        "total_orders": total_orders,
        "active_orders": active_orders,
        "delivered_orders": delivered_orders,
        "cancelled_orders": cancelled_orders,
        "online_riders": online_riders,
        "offline_riders": offline_riders,
        "available_riders": available_riders,
        "pending_dispatches": pending_dispatches,
        "avg_delivery_time_minutes": avg_delivery_time,
        "delayed_orders": len(delayed_order_ids),
    }


async def get_dispatch_monitoring(db: AsyncSession) -> dict[str, Any]:
    jobs = (await db.execute(select(DispatchJob).order_by(DispatchJob.created_at.desc()).limit(50))).scalars().all()
    offers = (await db.execute(select(RiderOffer).order_by(RiderOffer.created_at.desc()).limit(50))).scalars().all()
    orders = (await db.execute(select(Order))).scalars().all()
    assignments = (await db.execute(select(Assignment))).scalars().all()

    order_map = {o.id: o for o in orders}
    latencies: list[float] = []
    for a in assignments:
        o = order_map.get(a.order_id)
        if o and o.ready_at:
            lat = (_aware(a.assigned_at) - _aware(o.ready_at)).total_seconds()
            if lat >= 0:
                latencies.append(lat)

    surge = await get_surge_metrics(db)
    return {
        "orders_waiting_dispatch": sum(
            1 for j in jobs if j.status in {DispatchJobStatus.PENDING, DispatchJobStatus.OFFERED}
        ),
        "active_offers": sum(1 for o in offers if o.status == OfferStatus.PENDING),
        "accepted_offers": sum(1 for o in offers if o.status == OfferStatus.ACCEPTED),
        "expired_offers": sum(1 for o in offers if o.status == OfferStatus.EXPIRED),
        "dispatch_attempts": sum(j.attempts for j in jobs),
        "assigned_riders": len({a.rider_id for a in assignments if a.status == "ACTIVE"}),
        "batched_riders_active": sum(
            1 for cnt in Counter(a.rider_id for a in assignments if a.status == "ACTIVE").values() if cnt >= 2
        ),
        "avg_dispatch_latency_seconds": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "surge": surge,
        "jobs": [
            {
                "id": j.id,
                "order_id": j.order_id,
                "status": j.status.value,
                "attempts": j.attempts,
                "last_error": j.last_error,
                "assigned_rider_id": order_map[j.order_id].assigned_rider_id if j.order_id in order_map else None,
            }
            for j in jobs
        ],
        "offers": [
            {
                "id": off.id,
                "order_id": off.order_id,
                "rider_id": off.rider_id,
                "status": off.status.value,
                "attempt_number": off.attempt_number,
                "expires_at": off.expires_at.isoformat(),
            }
            for off in offers
        ],
    }


async def get_admin_analytics(db: AsyncSession) -> dict[str, Any]:
    orders = (await db.execute(select(Order).order_by(Order.created_at.asc()))).scalars().all()
    payments = (await db.execute(select(Payment))).scalars().all()
    riders = (await db.execute(select(Rider))).scalars().all()
    delays = (await db.execute(select(DelayClassification))).scalars().all()
    assignments = (await db.execute(select(Assignment))).scalars().all()

    by_bucket: dict[str, int] = defaultdict(int)
    status_counts = Counter(o.status.value for o in orders)
    for o in orders:
        bucket = _aware(o.created_at).strftime("%H:00")
        by_bucket[bucket] += 1

    paid_ok = sum(1 for p in payments if p.status == "SUCCEEDED")
    payment_success_rate = round((paid_ok / len(payments)) * 100.0, 1) if payments else 100.0

    total_cap = sum(r.capacity for r in riders)
    used_cap = sum(r.active_assignments_count for r in riders)
    rider_utilization_pct = round((used_cap / total_cap) * 100.0, 1) if total_cap > 0 else 0.0

    order_map = {o.id: o for o in orders}
    dispatch_secs = [
        (_aware(a.assigned_at) - _aware(order_map[a.order_id].ready_at)).total_seconds()
        for a in assignments
        if a.order_id in order_map and order_map[a.order_id].ready_at is not None
    ]
    avg_dispatch_seconds = round(sum(max(s, 0.0) for s in dispatch_secs) / len(dispatch_secs), 2) if dispatch_secs else 0.0

    delay_counts = Counter(d.reason.value for d in delays)

    return {
        "orders_over_time": [{"time": k, "orders": v} for k, v in by_bucket.items()],
        "status_distribution": [{"status": k, "count": v} for k, v in status_counts.items()],
        "rider_utilization_pct": rider_utilization_pct,
        "avg_dispatch_time_seconds": avg_dispatch_seconds,
        "payment_success_rate": payment_success_rate,
        "delay_reasons": [{"reason": k, "count": v} for k, v in delay_counts.items()],
    }


async def get_live_map_data(db: AsyncSession, redis: aioredis.Redis) -> dict[str, Any]:
    restaurants = (await db.execute(select(Restaurant))).scalars().all()
    riders = (await db.execute(select(Rider))).scalars().all()
    users = {u.id: u for u in (await db.execute(select(User))).scalars().all()}
    active_orders = (
        await db.execute(
            select(Order).where(Order.status.notin_([OrderStatus.DELIVERED, OrderStatus.CANCELLED]))
        )
    ).scalars().all()

    riders_out = []
    for r in riders:
        meta = await get_rider_live_meta(redis, r.id)
        is_online = meta.get("online_now") == "1"
        state = "offline"
        if is_online:
            state = "busy" if r.active_assignments_count >= r.capacity else "available"
        u = users.get(r.user_id)
        riders_out.append({
            "id": r.id,
            "name": u.full_name if u else f"Rider {r.id[:6]}",
            "state": state,
            "is_online": is_online,
            "capacity": r.capacity,
            "active_assignments_count": r.active_assignments_count,
            "lat": float(meta["lat"]) if "lat" in meta else r.last_lat,
            "lng": float(meta["lng"]) if "lng" in meta else r.last_lng,
        })

    return {
        "restaurants": [
            {"id": rest.id, "name": rest.name, "lat": rest.lat, "lng": rest.lng}
            for rest in restaurants
        ],
        "riders": riders_out,
        "active_orders": [
            {
                "id": o.id,
                "status": o.status.value,
                "restaurant_id": o.restaurant_id,
                "assigned_rider_id": o.assigned_rider_id,
                "delivery_lat": o.delivery_lat,
                "delivery_lng": o.delivery_lng,
            }
            for o in active_orders
        ],
    }

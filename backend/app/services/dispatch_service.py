import json
import logging
import time
from datetime import datetime, timedelta, timezone

import redis.asyncio as aioredis
from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.base import utcnow
from app.models.dispatch import Assignment, DispatchJob, DispatchJobStatus, OfferStatus, RiderOffer
from app.models.order import Order, OrderStatus, OutboxEvent
from app.models.restaurant import Restaurant
from app.models.rider import Rider
from app.models.user import User, UserRole
from app.schemas.rider import OfferAcceptResponse, OfferOut
from app.services.batch_service import evaluate_batch_compatibility
from app.services.location_service import (
    RIDER_META_PREFIX,
    TRACK_CHANNEL_PREFIX,
    find_nearby_online_riders,
    get_rider_live_meta,
)
from app.services.surge_service import (
    calculate_demand_score,
    get_search_radii_km,
    get_surge_state,
    prioritize_order_ids_by_surge,
    region_key,
)

logger = logging.getLogger(__name__)
DISPATCH_STREAM_KEY = "stream:dispatch"
DISPATCH_GROUP_NAME = "dispatch_workers"


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def publish_pending_outbox_events(db: AsyncSession, redis: aioredis.Redis) -> int:
    """Publish unpublished ORDER_READY_FOR_DISPATCH outbox events to Redis Streams."""
    events = (
        await db.execute(
            select(OutboxEvent)
            .where(
                OutboxEvent.event_type == "ORDER_READY_FOR_DISPATCH",
                OutboxEvent.published_at.is_(None),
            )
            .order_by(OutboxEvent.created_at.asc())
            .limit(100)
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()

    published_count = 0
    for ev in events:
        payload = json.loads(ev.payload_json)
        order_id = payload["order_id"]

        existing_job = (
            await db.execute(select(DispatchJob).where(DispatchJob.order_id == order_id))
        ).scalar_one_or_none()
        if existing_job is None:
            db.add(DispatchJob(order_id=order_id, status=DispatchJobStatus.PENDING, attempts=0))

        await redis.xadd(DISPATCH_STREAM_KEY, {"order_id": order_id, "outbox_id": ev.id})
        ev.published_at = utcnow()
        published_count += 1

    if published_count > 0:
        await db.commit()
    return published_count


async def process_dispatch_for_order(
    db: AsyncSession,
    redis: aioredis.Redis,
    order_id: str,
) -> RiderOffer | None:
    """Find nearest eligible online rider with available capacity and create a 30s offer."""
    settings = get_settings()
    now = utcnow()

    order = (
        await db.execute(select(Order).where(Order.id == order_id).with_for_update())
    ).scalar_one_or_none()
    if order is None:
        return None

    job = (
        await db.execute(select(DispatchJob).where(DispatchJob.order_id == order_id).with_for_update())
    ).scalar_one_or_none()
    if job is None:
        job = DispatchJob(order_id=order_id, status=DispatchJobStatus.PENDING, attempts=0)
        db.add(job)
        await db.flush()

    if order.status != OrderStatus.READY or order.assigned_rider_id is not None:
        job.status = (
            DispatchJobStatus.ASSIGNED
            if order.assigned_rider_id is not None
            else DispatchJobStatus.CANCELLED
        )
        await db.commit()
        return None

    # Idempotency against duplicate queue messages: if an unexpired PENDING offer exists, do nothing
    active_offers = (
        await db.execute(
            select(RiderOffer).where(
                RiderOffer.order_id == order_id,
                RiderOffer.status == OfferStatus.PENDING,
            )
        )
    ).scalars().all()
    for active in active_offers:
        if _ensure_aware(active.expires_at) > now:
            await db.commit()
            return active
        active.status = OfferStatus.EXPIRED

    restaurant = (
        await db.execute(select(Restaurant).where(Restaurant.id == order.restaurant_id))
    ).scalar_one_or_none()
    if restaurant is None:
        job.status = DispatchJobStatus.FAILED
        job.last_error = "Restaurant not found"
        await db.commit()
        return None

    # Riders who already rejected or expired an offer for this order
    prior_offers = (
        await db.execute(select(RiderOffer.rider_id).where(RiderOffer.order_id == order_id))
    ).scalars().all()
    excluded_rider_ids = set(prior_offers)

    chosen_rider: Rider | None = None
    surge_state = get_surge_state()
    radii = get_search_radii_km()
    used_expanded_radius = False
    base_nearby_count = 0

    for idx, radius_km in enumerate(radii):
        nearby = await find_nearby_online_riders(
            redis,
            lat=restaurant.lat,
            lng=restaurant.lng,
            radius_km=radius_km,
        )
        if idx == 0:
            base_nearby_count = len(nearby)
        candidate_ids = [rid for rid, _ in nearby if rid not in excluded_rider_ids]
        if not candidate_ids:
            continue

        riders_rows = (
            await db.execute(
                select(Rider).where(
                    Rider.id.in_(candidate_ids),
                    Rider.active_assignments_count < Rider.capacity,
                )
            )
        ).scalars().all()
        riders_by_id = {r.id: r for r in riders_rows}
        for rid in candidate_ids:
            cand = riders_by_id.get(rid)
            if cand is None:
                continue
            if cand.active_assignments_count == 0:
                chosen_rider = cand
                if idx > 0:
                    used_expanded_radius = True
                break
            if settings.ENABLE_ROUTE_BATCHING and cand.active_assignments_count < settings.BATCH_MAX_ORDERS:
                existing_order = (
                    await db.execute(
                        select(Order).where(
                            Order.assigned_rider_id == cand.id,
                            Order.status.in_([OrderStatus.READY, OrderStatus.PICKED_UP]),
                        )
                    )
                ).scalars().first()
                if existing_order is not None:
                    existing_rest = (
                        await db.execute(select(Restaurant).where(Restaurant.id == existing_order.restaurant_id))
                    ).scalar_one_or_none()
                    if existing_rest is not None:
                        meta = await get_rider_live_meta(redis, cand.id)
                        r_pos = (
                            (float(meta["lat"]), float(meta["lng"]))
                            if "lat" in meta and "lng" in meta
                            else None
                        )
                        eval_res = evaluate_batch_compatibility(
                            r_pos, existing_order, existing_rest, order, restaurant
                        )
                        if not eval_res.compatible:
                            continue
                chosen_rider = cand
                if idx > 0:
                    used_expanded_radius = True
                break
        if chosen_rider is not None:
            break

    if settings.ENABLE_SURGE_DISPATCH:
        regional_counts = await surge_state.get_regional_pending_counts(db)
        pending_cnt = regional_counts.get(region_key(restaurant.lat, restaurant.lng), 1)
        ratio, _ = calculate_demand_score(pending_cnt, base_nearby_count, 0.0)
        if ratio > surge_state.max_demand_ratio_seen:
            surge_state.max_demand_ratio_seen = ratio
        if ratio >= settings.SURGE_DEMAND_RATIO_THRESHOLD:
            surge_state.surge_prioritized_dispatches += 1
        if used_expanded_radius:
            surge_state.radius_expansions_count += 1

    if chosen_rider is None:
        job.status = DispatchJobStatus.PENDING
        job.attempts += 1
        job.next_retry_at = now + timedelta(seconds=5)
        job.last_error = "NO_ELIGIBLE_RIDER_AVAILABLE"
        await db.commit()
        return None

    offer = RiderOffer(
        order_id=order.id,
        rider_id=chosen_rider.id,
        status=OfferStatus.PENDING,
        attempt_number=job.attempts + 1,
        expires_at=now + timedelta(seconds=settings.OFFER_TTL_SECONDS),
    )
    db.add(offer)
    job.status = DispatchJobStatus.OFFERED
    job.attempts += 1
    job.next_retry_at = offer.expires_at
    job.last_error = None
    await db.commit()
    await db.refresh(offer)
    return offer


async def expire_stale_offers(db: AsyncSession, redis: aioredis.Redis) -> int:
    """Expire timed-out PENDING offers and re-dispatch their orders."""
    now = utcnow()
    pending_offers = (
        await db.execute(
            select(RiderOffer)
            .where(RiderOffer.status == OfferStatus.PENDING)
            .with_for_update()
        )
    ).scalars().all()

    expired_order_ids: list[str] = []
    for offer in pending_offers:
        if _ensure_aware(offer.expires_at) <= now:
            offer.status = OfferStatus.EXPIRED
            expired_order_ids.append(offer.order_id)

    if expired_order_ids:
        await db.commit()
        for oid in set(expired_order_ids):
            await process_dispatch_for_order(db, redis, oid)
    return len(expired_order_ids)


async def recover_pending_dispatch_jobs(db: AsyncSession, redis: aioredis.Redis) -> int:
    """Recover pending or stale dispatch jobs after worker restarts or retry backoff."""
    now = utcnow()
    jobs = (
        await db.execute(
            select(DispatchJob).where(
                DispatchJob.status.in_([DispatchJobStatus.PENDING, DispatchJobStatus.OFFERED])
            )
        )
    ).scalars().all()

    due_order_ids = [
        job.order_id
        for job in jobs
        if job.next_retry_at is None or _ensure_aware(job.next_retry_at) <= now
    ]
    if not due_order_ids:
        return 0

    ordered_ids = await prioritize_order_ids_by_surge(db, due_order_ids)
    for oid in ordered_ids:
        await process_dispatch_for_order(db, redis, oid)
    return len(ordered_ids)


async def get_rider_offers(db: AsyncSession, rider_id: str, user: User) -> list[OfferOut]:
    if user.role != UserRole.ADMIN:
        if not user.rider_profile or user.rider_profile.id != rider_id:
            raise AppError("FORBIDDEN", "You can only view your own offers", status.HTTP_403_FORBIDDEN)

    now = utcnow()
    offers = (
        await db.execute(
            select(RiderOffer)
            .where(RiderOffer.rider_id == rider_id, RiderOffer.status == OfferStatus.PENDING)
            .order_by(RiderOffer.created_at.desc())
        )
    ).scalars().all()

    results: list[OfferOut] = []
    for off in offers:
        if _ensure_aware(off.expires_at) <= now:
            continue
        order = (await db.execute(select(Order).where(Order.id == off.order_id))).scalar_one_or_none()
        if order is None or order.status != OrderStatus.READY or order.assigned_rider_id is not None:
            continue
        rest = (await db.execute(select(Restaurant).where(Restaurant.id == order.restaurant_id))).scalar_one_or_none()
        results.append(
            OfferOut(
                offer_id=off.id,
                order_id=off.order_id,
                restaurant_id=order.restaurant_id,
                restaurant_name=rest.name if rest else None,
                restaurant_lat=rest.lat if rest else None,
                restaurant_lng=rest.lng if rest else None,
                delivery_address=order.delivery_address,
                delivery_lat=order.delivery_lat,
                delivery_lng=order.delivery_lng,
                expires_at=off.expires_at,
                status=off.status.value,
            )
        )
    return results


async def accept_offer(
    db: AsyncSession,
    redis: aioredis.Redis,
    rider_id: str,
    offer_id: str,
    user: User,
) -> OfferAcceptResponse:
    if user.role != UserRole.ADMIN:
        if not user.rider_profile or user.rider_profile.id != rider_id:
            raise AppError("FORBIDDEN", "You can only accept your own offers", status.HTTP_403_FORBIDDEN)

    # First read offer to know order_id for consistent lock ordering (Order -> Rider -> Offer)
    offer_lookup = (
        await db.execute(select(RiderOffer).where(RiderOffer.id == offer_id))
    ).scalar_one_or_none()
    if offer_lookup is None or offer_lookup.rider_id != rider_id:
        raise AppError("OFFER_NOT_FOUND", "Offer not found for this rider", status.HTTP_404_NOT_FOUND)

    # Lock Order first, then Rider, then Offer to prevent deadlocks
    order = (
        await db.execute(select(Order).where(Order.id == offer_lookup.order_id).with_for_update())
    ).scalar_one_or_none()
    rider = (
        await db.execute(select(Rider).where(Rider.id == rider_id).with_for_update())
    ).scalar_one_or_none()
    offer = (
        await db.execute(select(RiderOffer).where(RiderOffer.id == offer_id).with_for_update())
    ).scalar_one_or_none()

    if order is None or rider is None or offer is None:
        raise AppError("OFFER_NOT_FOUND", "Offer, order, or rider not found", status.HTTP_404_NOT_FOUND)

    now = utcnow()
    if offer.status != OfferStatus.PENDING:
        raise AppError("OFFER_NOT_PENDING", f"Offer is already {offer.status.value}", status.HTTP_409_CONFLICT)

    if _ensure_aware(offer.expires_at) <= now:
        offer.status = OfferStatus.EXPIRED
        await db.commit()
        raise AppError("OFFER_EXPIRED", "This delivery offer has expired", status.HTTP_410_GONE)

    if order.status != OrderStatus.READY:
        raise AppError(
            "ORDER_NOT_DISPATCHABLE",
            f"Order cannot be assigned in {order.status.value} state",
            status.HTTP_409_CONFLICT,
        )

    if order.assigned_rider_id is not None:
        raise AppError("ORDER_ALREADY_ASSIGNED", "Order has already been assigned to a rider", status.HTTP_409_CONFLICT)

    if rider.active_assignments_count >= rider.capacity:
        raise AppError("RIDER_CAPACITY_EXCEEDED", "Rider has reached maximum active delivery capacity", status.HTTP_409_CONFLICT)

    settings = get_settings()
    if settings.ENABLE_ROUTE_BATCHING and rider.active_assignments_count >= 1:
        if rider.active_assignments_count >= settings.BATCH_MAX_ORDERS:
            raise AppError("BATCH_LIMIT_EXCEEDED", "Rider has reached maximum batch size", status.HTTP_409_CONFLICT)
        existing_order = (
            await db.execute(
                select(Order).where(
                    Order.assigned_rider_id == rider.id,
                    Order.status.in_([OrderStatus.READY, OrderStatus.PICKED_UP]),
                )
            )
        ).scalars().first()
        if existing_order is not None:
            existing_rest = (
                await db.execute(select(Restaurant).where(Restaurant.id == existing_order.restaurant_id))
            ).scalar_one_or_none()
            new_rest = (
                await db.execute(select(Restaurant).where(Restaurant.id == order.restaurant_id))
            ).scalar_one_or_none()
            if existing_rest is not None and new_rest is not None:
                meta = await get_rider_live_meta(redis, rider.id)
                r_pos = (float(meta["lat"]), float(meta["lng"])) if "lat" in meta and "lng" in meta else None
                eval_res = evaluate_batch_compatibility(r_pos, existing_order, existing_rest, order, new_rest)
                if not eval_res.compatible:
                    raise AppError(
                        "BATCH_ROUTE_INCOMPATIBLE",
                        f"Order is not route-compatible with active delivery ({eval_res.reason}: detour {eval_res.detour_km} km)",
                        status.HTTP_409_CONFLICT,
                    )

    # Atomic conditional UPDATEs guarantee safety even on databases without FOR UPDATE (e.g. SQLite)
    order_upd = await db.execute(
        update(Order)
        .where(
            Order.id == order.id,
            Order.status == OrderStatus.READY,
            Order.assigned_rider_id.is_(None),
        )
        .values(assigned_rider_id=rider.id)
    )
    if order_upd.rowcount == 0:
        await db.rollback()
        raise AppError("ORDER_ALREADY_ASSIGNED", "Order has already been assigned to a rider", status.HTTP_409_CONFLICT)

    rider_upd = await db.execute(
        update(Rider)
        .where(
            Rider.id == rider.id,
            Rider.active_assignments_count < Rider.capacity,
        )
        .values(active_assignments_count=Rider.active_assignments_count + 1)
    )
    if rider_upd.rowcount == 0:
        await db.rollback()
        raise AppError("RIDER_CAPACITY_EXCEEDED", "Rider has reached maximum active delivery capacity", status.HTTP_409_CONFLICT)

    assignment = Assignment(
        order_id=order.id,
        rider_id=rider.id,
        status="ACTIVE",
        assigned_at=now,
    )
    db.add(assignment)
    offer.status = OfferStatus.ACCEPTED
    offer.responded_at = now

    # Cancel any other pending offers for this order
    other_offers = (
        await db.execute(
            select(RiderOffer).where(
                RiderOffer.order_id == order.id,
                RiderOffer.id != offer.id,
                RiderOffer.status == OfferStatus.PENDING,
            )
        )
    ).scalars().all()
    for other in other_offers:
        other.status = OfferStatus.CANCELLED

    job = (
        await db.execute(select(DispatchJob).where(DispatchJob.order_id == order.id).with_for_update())
    ).scalar_one_or_none()
    if job is not None:
        job.status = DispatchJobStatus.ASSIGNED

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise AppError("ORDER_ALREADY_ASSIGNED", "Order has already been assigned", status.HTTP_409_CONFLICT)

    # Update Redis metadata and publish tracking event
    await db.refresh(rider)
    await redis.hset(
        f"{RIDER_META_PREFIX}{rider.id}",
        "active_assignments_count",
        str(rider.active_assignments_count),
    )
    await redis.publish(
        f"{TRACK_CHANNEL_PREFIX}{order.id}",
        json.dumps({
            "type": "rider_assigned",
            "order_id": order.id,
            "status": order.status.value,
            "rider_id": rider.id,
            "timestamp": int(time.time()),
        }),
    )

    return OfferAcceptResponse(
        offer_id=offer.id,
        order_id=order.id,
        rider_id=rider.id,
        assignment_id=assignment.id,
        status="ASSIGNED",
    )


async def reject_offer(
    db: AsyncSession,
    redis: aioredis.Redis,
    rider_id: str,
    offer_id: str,
    user: User,
) -> dict[str, str]:
    if user.role != UserRole.ADMIN:
        if not user.rider_profile or user.rider_profile.id != rider_id:
            raise AppError("FORBIDDEN", "You can only reject your own offers", status.HTTP_403_FORBIDDEN)

    offer = (
        await db.execute(select(RiderOffer).where(RiderOffer.id == offer_id).with_for_update())
    ).scalar_one_or_none()
    if offer is None or offer.rider_id != rider_id:
        raise AppError("OFFER_NOT_FOUND", "Offer not found", status.HTTP_404_NOT_FOUND)
    if offer.status != OfferStatus.PENDING:
        raise AppError("OFFER_NOT_PENDING", f"Offer is already {offer.status.value}", status.HTTP_409_CONFLICT)

    offer.status = OfferStatus.REJECTED
    offer.responded_at = utcnow()
    await db.commit()

    await process_dispatch_for_order(db, redis, offer.order_id)
    return {"status": "rejected", "offer_id": offer.id}

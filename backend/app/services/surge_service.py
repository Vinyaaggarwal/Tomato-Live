import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.restaurant import Restaurant


def region_key(lat: float, lng: float) -> str:
    """Bucket coordinates into ~2.7km regional cells for scoped demand calculation."""
    cell_lat = round(lat / 0.025) * 0.025
    cell_lng = round(lng / 0.025) * 0.025
    return f"{cell_lat:.3f}:{cell_lng:.3f}"


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class SurgeState:
    def __init__(self) -> None:
        self._cache_expires_at: float = 0.0
        self._regional_pending: dict[str, int] = {}
        self.radius_expansions_count: int = 0
        self.surge_prioritized_dispatches: int = 0
        self.max_demand_ratio_seen: float = 0.0

    def invalidate_cache(self) -> None:
        self._cache_expires_at = 0.0

    async def get_regional_pending_counts(self, db: AsyncSession, force_refresh: bool = False) -> dict[str, int]:
        settings = get_settings()
        now = time.monotonic()
        if not force_refresh and now < self._cache_expires_at:
            return self._regional_pending

        rows = (
            await db.execute(
                select(Restaurant.lat, Restaurant.lng)
                .join(Order, Order.restaurant_id == Restaurant.id)
                .where(
                    Order.status == OrderStatus.READY,
                    Order.assigned_rider_id.is_(None),
                )
            )
        ).all()

        counts: dict[str, int] = defaultdict(int)
        for lat, lng in rows:
            counts[region_key(lat, lng)] += 1

        self._regional_pending = dict(counts)
        self._cache_expires_at = now + max(settings.SURGE_CACHE_TTL_SECONDS, 1)
        return self._regional_pending


_surge_state = SurgeState()


def get_surge_state() -> SurgeState:
    return _surge_state


def calculate_demand_score(
    pending_in_region: int,
    available_riders: int,
    wait_seconds: float,
) -> tuple[float, float]:
    """Compute (demand_ratio, demand_score) balancing regional surge and wait-time fairness."""
    settings = get_settings()
    demand_ratio = pending_in_region / max(available_riders, 1)
    wait_bonus = (max(wait_seconds, 0.0) / 60.0) * settings.SURGE_WAIT_WEIGHT_PER_MIN
    demand_score = demand_ratio + wait_bonus
    return round(demand_ratio, 3), round(demand_score, 3)


def get_search_radii_km() -> list[float]:
    settings = get_settings()
    base = settings.DISPATCH_RADIUS_KM
    if not settings.ENABLE_SURGE_DISPATCH or settings.SURGE_MAX_RADIUS_KM <= base:
        return [base]
    mid = round(min(base * 1.5, settings.SURGE_MAX_RADIUS_KM), 2)
    radii = [base]
    if mid > base:
        radii.append(mid)
    if settings.SURGE_MAX_RADIUS_KM > mid:
        radii.append(settings.SURGE_MAX_RADIUS_KM)
    return radii


async def prioritize_order_ids_by_surge(
    db: AsyncSession,
    order_ids: list[str],
) -> list[str]:
    """Sort pending order IDs by descending demand_score (regional demand + wait time)."""
    settings = get_settings()
    if not settings.ENABLE_SURGE_DISPATCH or len(order_ids) <= 1:
        return order_ids

    regional_counts = await _surge_state.get_regional_pending_counts(db)
    rows = (
        await db.execute(
            select(Order.id, Order.ready_at, Order.created_at, Restaurant.lat, Restaurant.lng)
            .join(Restaurant, Order.restaurant_id == Restaurant.id)
            .where(Order.id.in_(order_ids))
        )
    ).all()

    now = datetime.now(timezone.utc)
    scored: list[tuple[float, str]] = []
    seen: set[str] = set()
    for oid, ready_at, created_at, lat, lng in rows:
        seen.add(oid)
        rkey = region_key(lat, lng)
        pending = regional_counts.get(rkey, 1)
        wait_secs = (now - _aware(ready_at or created_at)).total_seconds()
        _, score = calculate_demand_score(pending, available_riders=1, wait_seconds=wait_secs)
        scored.append((score, oid))

    scored.sort(key=lambda item: item[0], reverse=True)
    ordered = [oid for _, oid in scored]
    for oid in order_ids:
        if oid not in seen:
            ordered.append(oid)
    return ordered


async def get_surge_metrics(db: AsyncSession) -> dict[str, Any]:
    settings = get_settings()
    regional_counts = await _surge_state.get_regional_pending_counts(db, force_refresh=True)
    active_surge_regions = sum(
        1 for cnt in regional_counts.values() if cnt >= settings.SURGE_DEMAND_RATIO_THRESHOLD
    )
    return {
        "surge_enabled": settings.ENABLE_SURGE_DISPATCH,
        "surge_threshold": settings.SURGE_DEMAND_RATIO_THRESHOLD,
        "base_radius_km": settings.DISPATCH_RADIUS_KM,
        "max_radius_km": settings.SURGE_MAX_RADIUS_KM,
        "active_surge_regions": active_surge_regions,
        "radius_expansions_count": _surge_state.radius_expansions_count,
        "surge_prioritized_dispatches": _surge_state.surge_prioritized_dispatches,
        "max_demand_ratio": round(_surge_state.max_demand_ratio_seen, 2),
        "regions": [
            {
                "region": reg,
                "pending_orders": cnt,
                "is_surge": cnt >= settings.SURGE_DEMAND_RATIO_THRESHOLD,
            }
            for reg, cnt in sorted(regional_counts.items())
        ],
    }

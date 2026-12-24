from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_role
from app.core.database import get_db
from app.core.redis_client import get_redis
from app.models.order import Order, OrderStatus
from app.models.user import User, UserRole
from app.services.analytics_service import (
    get_admin_analytics,
    get_admin_overview,
    get_dispatch_monitoring,
    get_live_map_data,
)
from app.services.simulation_service import (
    get_simulation_status,
    start_simulation,
    stop_simulation,
)

router = APIRouter(prefix="/api", tags=["Admin & Analytics"])


class SimulationStartRequest(BaseModel):
    riders: int = Field(default=20, ge=1, le=200)
    restaurants: int = Field(default=5, ge=1, le=50)
    customers: int = Field(default=40, ge=1, le=500)
    orders: int = Field(default=50, ge=1, le=400)


@router.get("/admin/overview")
async def admin_overview(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_admin_overview(db, get_redis())


@router.get("/admin/dispatch")
async def admin_dispatch(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_dispatch_monitoring(db)


@router.get("/admin/analytics")
async def admin_analytics(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_admin_analytics(db)


@router.get("/admin/live-map")
async def admin_live_map(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_live_map_data(db, get_redis())


@router.get("/restaurants/me/analytics")
async def restaurant_analytics(
    current_user: User = Depends(require_role(UserRole.RESTAURANT)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rest_id = current_user.restaurant_profile.id if current_user.restaurant_profile else None
    if not rest_id:
        return {"total_orders": 0, "revenue": 0.0, "delivered_orders": 0, "avg_prep_minutes": 0}
    orders = (await db.execute(select(Order).where(Order.restaurant_id == rest_id))).scalars().all()
    revenue = sum(o.total_cents for o in orders if o.payment_status == "SUCCEEDED") / 100.0
    delivered = sum(1 for o in orders if o.status == OrderStatus.DELIVERED)
    return {
        "total_orders": len(orders),
        "revenue": round(revenue, 2),
        "delivered_orders": delivered,
        "pending_orders": sum(1 for o in orders if o.status in {OrderStatus.PLACED, OrderStatus.ACCEPTED, OrderStatus.READY}),
    }


@router.post("/admin/simulation/start")
async def admin_sim_start(
    payload: SimulationStartRequest,
    request: Request,
    _: User = Depends(require_role(UserRole.ADMIN)),
) -> dict[str, Any]:
    base_url = str(request.base_url).rstrip("/")
    return start_simulation(
        base_url=base_url,
        riders=payload.riders,
        restaurants=payload.restaurants,
        customers=payload.customers,
        orders=payload.orders,
    )


@router.post("/admin/simulation/stop")
async def admin_sim_stop(
    _: User = Depends(require_role(UserRole.ADMIN)),
) -> dict[str, Any]:
    return stop_simulation()


@router.get("/admin/simulation/status")
async def admin_sim_status(
    _: User = Depends(require_role(UserRole.ADMIN)),
) -> dict[str, Any]:
    return get_simulation_status()

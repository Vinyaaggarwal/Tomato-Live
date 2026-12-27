from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.rate_limiter import enforce_rate_limit
from app.core.redis_client import get_redis
from app.models.rider import Rider
from app.models.user import User, UserRole
from app.schemas.rider import (
    LocationUpdateRequest,
    LocationUpdateResponse,
    OfferAcceptResponse,
    OffersListResponse,
    RiderProfileResponse,
)
from app.services.dispatch_service import accept_offer, get_rider_offers, reject_offer
from app.services.location_service import get_rider_live_meta, update_rider_location

router = APIRouter(prefix="/api/riders", tags=["Riders & Dispatch"])


@router.get("", response_model=list[RiderProfileResponse])
async def list_riders(
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> list[RiderProfileResponse]:
    riders = (await db.execute(select(Rider))).scalars().all()
    redis = get_redis()
    out: list[RiderProfileResponse] = []
    for r in riders:
        meta = await get_rider_live_meta(redis, r.id)
        out.append(
            RiderProfileResponse(
                id=r.id,
                user_id=r.user_id,
                vehicle_type=r.vehicle_type,
                capacity=r.capacity,
                active_assignments_count=r.active_assignments_count,
                is_online=meta.get("online_now") == "1",
                last_lat=float(meta["lat"]) if "lat" in meta else r.last_lat,
                last_lng=float(meta["lng"]) if "lng" in meta else r.last_lng,
                last_seen_at=r.last_seen_at,
            )
        )
    return out


@router.post("/{rider_id}/location", response_model=LocationUpdateResponse)
async def ingest_rider_location(
    rider_id: str,
    payload: LocationUpdateRequest,
    current_user: User = Depends(require_role(UserRole.RIDER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> LocationUpdateResponse:
    if current_user.role != UserRole.ADMIN:
        if not current_user.rider_profile or current_user.rider_profile.id != rider_id:
            raise AppError("FORBIDDEN", "You can only update your own location", status.HTTP_403_FORBIDDEN)

    settings = get_settings()
    await enforce_rate_limit("rider_location", rider_id, settings.RATE_LIMIT_RIDER_LOCATION_PER_MIN)

    rider = (await db.execute(select(Rider).where(Rider.id == rider_id))).scalar_one_or_none()
    if rider is None:
        raise AppError("RIDER_NOT_FOUND", "Rider not found", status.HTTP_404_NOT_FOUND)

    redis = get_redis()
    now_ts = await update_rider_location(redis, db, rider, payload.lat, payload.lng)
    return LocationUpdateResponse(
        rider_id=rider.id,
        lat=payload.lat,
        lng=payload.lng,
        is_online=True,
        last_seen_at=now_ts,
    )


@router.get("/{rider_id}/offers", response_model=OffersListResponse)
async def list_rider_offers(
    rider_id: str,
    current_user: User = Depends(require_role(UserRole.RIDER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> OffersListResponse:
    offers = await get_rider_offers(db, rider_id, current_user)
    return OffersListResponse(offers=offers)


@router.post("/{rider_id}/offers/{offer_id}/accept", response_model=OfferAcceptResponse)
async def accept_rider_offer(
    rider_id: str,
    offer_id: str,
    current_user: User = Depends(require_role(UserRole.RIDER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> OfferAcceptResponse:
    settings = get_settings()
    await enforce_rate_limit("offer_accept", rider_id, settings.RATE_LIMIT_OFFER_ACCEPT_PER_MIN)
    redis = get_redis()
    return await accept_offer(db, redis, rider_id, offer_id, current_user)


@router.post("/{rider_id}/offers/{offer_id}/reject")
async def reject_rider_offer(
    rider_id: str,
    offer_id: str,
    current_user: User = Depends(require_role(UserRole.RIDER, UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    redis = get_redis()
    return await reject_offer(db, redis, rider_id, offer_id, current_user)

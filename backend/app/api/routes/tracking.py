import asyncio
import json
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import bearer_scheme
from app.core.database import get_db, get_session_factory
from app.core.exceptions import AppError
from app.core.redis_client import get_redis
from app.core.security import decode_access_token
from app.models.order import Order, OrderStatus
from app.models.user import User
from app.services.location_service import TRACK_CHANNEL_PREFIX
from app.services.order_service import _authorize_order_view
from app.services.tracking_service import build_tracking_snapshot

router = APIRouter(prefix="/api/orders", tags=["Tracking"])


async def _get_sse_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    token: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    raw_token = credentials.credentials if credentials and credentials.credentials else token
    if not raw_token:
        raise AppError("UNAUTHORIZED", "Authentication credentials were not provided", status.HTTP_401_UNAUTHORIZED)
    try:
        payload = decode_access_token(raw_token)
    except ValueError:
        raise AppError("INVALID_TOKEN", "Invalid or expired authentication token", status.HTTP_401_UNAUTHORIZED)

    user_id = payload.get("sub")
    if not user_id:
        raise AppError("INVALID_TOKEN", "Token missing subject claim", status.HTTP_401_UNAUTHORIZED)

    stmt = (
        select(User)
        .options(
            selectinload(User.customer_profile),
            selectinload(User.restaurant_profile),
            selectinload(User.rider_profile),
        )
        .where(User.id == user_id)
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AppError("UNAUTHORIZED", "User account not found or inactive", status.HTTP_401_UNAUTHORIZED)
    return user


@router.get("/{order_id}/track")
async def track_order(
    order_id: str,
    request: Request,
    once: bool = Query(default=False, description="Return initial snapshot and close stream (useful for tests)"),
    current_user: User = Depends(_get_sse_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)
    _authorize_order_view(order, current_user)

    redis = get_redis()
    initial_snapshot = await build_tracking_snapshot(db, redis, order)

    async def event_stream() -> AsyncGenerator[str, None]:
        yield f"event: snapshot\ndata: {json.dumps(initial_snapshot)}\n\n"
        if once or order.status in {OrderStatus.DELIVERED, OrderStatus.CANCELLED}:
            return

        pubsub = redis.pubsub()
        channel = f"{TRACK_CHANNEL_PREFIX}{order_id}"
        await pubsub.subscribe(channel)
        session_factory = get_session_factory()
        try:
            while True:
                if await request.is_disconnected():
                    break
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("type") == "message":
                    async with session_factory() as fresh_db:
                        fresh_order = (
                            await fresh_db.execute(select(Order).where(Order.id == order_id))
                        ).scalar_one_or_none()
                        if fresh_order is None:
                            break
                        snap = await build_tracking_snapshot(fresh_db, redis, fresh_order)
                    yield f"event: update\ndata: {json.dumps(snap)}\n\n"
                    if snap["status"] in {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}:
                        break
                else:
                    yield ": keep-alive\n\n"
                    await asyncio.sleep(0.5)
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

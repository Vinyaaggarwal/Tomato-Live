import hashlib
import json

from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import AppError
from app.core.redis_client import get_redis
from app.models.base import utcnow
from app.models.dispatch import Assignment, DispatchJob, DispatchJobStatus, OfferStatus, RiderOffer
from app.models.order import (
    ALLOWED_TRANSITIONS,
    CANCELLABLE_STATUSES,
    IdempotencyKey,
    Order,
    OrderItem,
    OrderStatus,
    OrderStatusHistory,
    OutboxEvent,
)
from app.models.payment import Payment
from app.models.restaurant import MenuItem, Restaurant
from app.models.rider import Rider
from app.models.user import User, UserRole
from app.schemas.order import OrderCreateRequest, OrderItemResponse, OrderResponse, OrderStatusHistoryResponse


def to_order_response(order: Order) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        customer_id=order.customer_id,
        restaurant_id=order.restaurant_id,
        assigned_rider_id=order.assigned_rider_id,
        status=order.status,
        payment_status=order.payment_status,
        total=round(order.total_cents / 100.0, 2),
        total_cents=order.total_cents,
        delivery_address=order.delivery_address,
        delivery_lat=order.delivery_lat,
        delivery_lng=order.delivery_lng,
        notes=order.notes,
        created_at=order.created_at,
        updated_at=order.updated_at,
        ready_at=order.ready_at,
        picked_up_at=order.picked_up_at,
        delivered_at=order.delivered_at,
        cancelled_at=order.cancelled_at,
        items=[OrderItemResponse.model_validate(i) for i in order.items],
        status_history=[OrderStatusHistoryResponse.model_validate(h) for h in order.status_history],
    )


async def _load_order(db: AsyncSession, order_id: str, lock: bool = False) -> Order | None:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order_id)
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


def _compute_payload_hash(payload: OrderCreateRequest) -> str:
    canonical = json.dumps(payload.model_dump(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def create_order(
    db: AsyncSession,
    current_user: User,
    payload: OrderCreateRequest,
    idempotency_key: str | None,
) -> tuple[OrderResponse, bool]:
    if not current_user.customer_profile:
        raise AppError("FORBIDDEN", "Only customers can place orders", status.HTTP_403_FORBIDDEN)
    if not idempotency_key or not idempotency_key.strip():
        raise AppError("MISSING_IDEMPOTENCY_KEY", "Idempotency-Key header is required", status.HTTP_400_BAD_REQUEST)

    key = idempotency_key.strip()
    customer_id = current_user.customer_profile.id
    req_hash = _compute_payload_hash(payload)

    existing_key = (
        await db.execute(
            select(IdempotencyKey).where(
                IdempotencyKey.customer_id == customer_id,
                IdempotencyKey.idempotency_key == key,
            )
        )
    ).scalar_one_or_none()

    if existing_key is not None:
        if existing_key.request_hash != req_hash:
            raise AppError(
                "IDEMPOTENCY_KEY_CONFLICT",
                "Idempotency-Key was already used with a different request payload",
                status.HTTP_409_CONFLICT,
            )
        existing_order = await _load_order(db, existing_key.order_id)
        if existing_order is not None:
            return to_order_response(existing_order), False

    restaurant = (
        await db.execute(select(Restaurant).where(Restaurant.id == payload.restaurant_id))
    ).scalar_one_or_none()
    if restaurant is None:
        raise AppError("RESTAURANT_NOT_FOUND", "Restaurant not found", status.HTTP_404_NOT_FOUND)
    if not restaurant.is_open:
        raise AppError("RESTAURANT_CLOSED", "Restaurant is currently closed", status.HTTP_400_BAD_REQUEST)

    menu_item_ids = [item.menu_item_id for item in payload.items]
    menu_items_result = await db.execute(
        select(MenuItem).where(
            MenuItem.id.in_(menu_item_ids),
            MenuItem.restaurant_id == restaurant.id,
        )
    )
    menu_map = {m.id: m for m in menu_items_result.scalars().all()}

    total_cents = 0
    order_items: list[OrderItem] = []
    for req_item in payload.items:
        menu_item = menu_map.get(req_item.menu_item_id)
        if menu_item is None:
            raise AppError(
                "MENU_ITEM_NOT_FOUND",
                f"Menu item {req_item.menu_item_id} does not belong to this restaurant",
                status.HTTP_404_NOT_FOUND,
            )
        if not menu_item.is_available:
            raise AppError(
                "MENU_ITEM_UNAVAILABLE",
                f"Menu item {menu_item.name} is currently unavailable",
                status.HTTP_400_BAD_REQUEST,
            )
        total_cents += menu_item.price_cents * req_item.quantity
        order_items.append(
            OrderItem(
                menu_item_id=menu_item.id,
                name_snapshot=menu_item.name,
                unit_price_cents=menu_item.price_cents,
                quantity=req_item.quantity,
            )
        )

    order = Order(
        customer_id=customer_id,
        restaurant_id=restaurant.id,
        status=OrderStatus.PLACED,
        payment_status="PENDING",
        total_cents=total_cents,
        delivery_address=payload.delivery_address,
        delivery_lat=payload.delivery_lat,
        delivery_lng=payload.delivery_lng,
        notes=payload.notes,
    )
    db.add(order)
    await db.flush()

    for oi in order_items:
        oi.order_id = order.id
        db.add(oi)

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status=OrderStatus.PLACED,
            changed_by_user_id=current_user.id,
            reason="Order placed by customer",
        )
    )
    db.add(
        Payment(
            order_id=order.id,
            amount_cents=total_cents,
            status="PENDING",
        )
    )
    db.add(
        IdempotencyKey(
            customer_id=customer_id,
            idempotency_key=key,
            request_hash=req_hash,
            order_id=order.id,
        )
    )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raced_key = (
            await db.execute(
                select(IdempotencyKey).where(
                    IdempotencyKey.customer_id == customer_id,
                    IdempotencyKey.idempotency_key == key,
                )
            )
        ).scalar_one_or_none()
        if raced_key is not None:
            if raced_key.request_hash != req_hash:
                raise AppError(
                    "IDEMPOTENCY_KEY_CONFLICT",
                    "Idempotency-Key was already used with a different request payload",
                    status.HTTP_409_CONFLICT,
                )
            raced_order = await _load_order(db, raced_key.order_id)
            if raced_order is not None:
                return to_order_response(raced_order), False
        raise

    loaded = await _load_order(db, order.id)
    assert loaded is not None
    return to_order_response(loaded), True


def _authorize_order_view(order: Order, user: User) -> None:
    if user.role == UserRole.ADMIN:
        return
    if user.role == UserRole.CUSTOMER and user.customer_profile and order.customer_id == user.customer_profile.id:
        return
    if user.role == UserRole.RESTAURANT and user.restaurant_profile and order.restaurant_id == user.restaurant_profile.id:
        return
    if user.role == UserRole.RIDER and user.rider_profile and order.assigned_rider_id == user.rider_profile.id:
        return
    raise AppError("FORBIDDEN", "You are not authorized to access this order", status.HTTP_403_FORBIDDEN)


async def get_order_for_user(db: AsyncSession, order_id: str, user: User) -> OrderResponse:
    order = await _load_order(db, order_id)
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)
    _authorize_order_view(order, user)
    return to_order_response(order)


async def list_orders_for_user(db: AsyncSession, user: User) -> list[OrderResponse]:
    stmt = select(Order).options(selectinload(Order.items), selectinload(Order.status_history))
    if user.role == UserRole.CUSTOMER and user.customer_profile:
        stmt = stmt.where(Order.customer_id == user.customer_profile.id)
    elif user.role == UserRole.RESTAURANT and user.restaurant_profile:
        stmt = stmt.where(Order.restaurant_id == user.restaurant_profile.id)
    elif user.role == UserRole.RIDER and user.rider_profile:
        stmt = stmt.where(Order.assigned_rider_id == user.rider_profile.id)
    elif user.role != UserRole.ADMIN:
        return []

    stmt = stmt.order_by(Order.created_at.desc())
    orders = (await db.execute(stmt)).scalars().all()
    return [to_order_response(o) for o in orders]


def _authorize_status_transition(order: Order, user: User, target_status: OrderStatus) -> None:
    if user.role == UserRole.ADMIN:
        return
    if user.role == UserRole.CUSTOMER:
        if not user.customer_profile or order.customer_id != user.customer_profile.id:
            raise AppError("FORBIDDEN", "You can only manage your own orders", status.HTTP_403_FORBIDDEN)
        if target_status != OrderStatus.CANCELLED:
            raise AppError("FORBIDDEN", "Customers can only cancel orders", status.HTTP_403_FORBIDDEN)
        return
    if user.role == UserRole.RESTAURANT:
        if not user.restaurant_profile or order.restaurant_id != user.restaurant_profile.id:
            raise AppError("FORBIDDEN", "You can only manage your own restaurant orders", status.HTTP_403_FORBIDDEN)
        if target_status not in {OrderStatus.ACCEPTED, OrderStatus.READY, OrderStatus.CANCELLED}:
            raise AppError(
                "FORBIDDEN",
                f"Restaurants cannot transition order to {target_status.value}",
                status.HTTP_403_FORBIDDEN,
            )
        return
    if user.role == UserRole.RIDER:
        if not user.rider_profile or order.assigned_rider_id != user.rider_profile.id:
            raise AppError("FORBIDDEN", "You are not assigned to this order", status.HTTP_403_FORBIDDEN)
        if target_status not in {OrderStatus.PICKED_UP, OrderStatus.DELIVERED}:
            raise AppError(
                "FORBIDDEN",
                f"Riders cannot transition order to {target_status.value}",
                status.HTTP_403_FORBIDDEN,
            )
        return
    raise AppError("FORBIDDEN", "Unauthorized role for order transition", status.HTTP_403_FORBIDDEN)


async def transition_order_status(
    db: AsyncSession,
    order_id: str,
    target_status: OrderStatus,
    user: User,
    reason: str | None = None,
) -> OrderResponse:
    order = await _load_order(db, order_id, lock=True)
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)

    _authorize_status_transition(order, user, target_status)

    if target_status == OrderStatus.CANCELLED:
        if order.status not in CANCELLABLE_STATUSES:
            raise AppError(
                "CANCELLATION_NOT_ALLOWED",
                f"Order cannot be cancelled once in {order.status.value} state",
                status.HTTP_400_BAD_REQUEST,
            )
    elif target_status not in ALLOWED_TRANSITIONS.get(order.status, set()):
        raise AppError(
            "ILLEGAL_STATE_TRANSITION",
            f"Cannot transition order from {order.status.value} to {target_status.value}",
            status.HTTP_400_BAD_REQUEST,
        )

    if target_status == OrderStatus.ACCEPTED and order.payment_status != "SUCCEEDED":
        raise AppError(
            "PAYMENT_REQUIRED",
            "Order cannot be accepted until payment has succeeded",
            status.HTTP_400_BAD_REQUEST,
        )

    now = utcnow()
    prev_status = order.status
    order.status = target_status

    if target_status == OrderStatus.READY:
        order.ready_at = now
        db.add(
            OutboxEvent(
                aggregate_type="order",
                aggregate_id=order.id,
                event_type="ORDER_READY_FOR_DISPATCH",
                payload_json=json.dumps({"order_id": order.id, "restaurant_id": order.restaurant_id}),
            )
        )
    elif target_status == OrderStatus.PICKED_UP:
        order.picked_up_at = now
    elif target_status == OrderStatus.DELIVERED:
        order.delivered_at = now
        if order.assigned_rider_id:
            rider = (
                await db.execute(select(Rider).where(Rider.id == order.assigned_rider_id).with_for_update())
            ).scalar_one_or_none()
            if rider and rider.active_assignments_count > 0:
                rider.active_assignments_count -= 1
            assignment = (
                await db.execute(select(Assignment).where(Assignment.order_id == order.id))
            ).scalar_one_or_none()
            if assignment:
                assignment.status = "COMPLETED"
                assignment.completed_at = now
    elif target_status == OrderStatus.CANCELLED:
        # Atomically transition to CANCELLED first so concurrent offer acceptance cannot race past it
        cancel_upd = await db.execute(
            update(Order)
            .where(
                Order.id == order.id,
                Order.status.in_(list(CANCELLABLE_STATUSES)),
            )
            .values(status=OrderStatus.CANCELLED, cancelled_at=now)
        )
        if cancel_upd.rowcount == 0:
            await db.rollback()
            raise AppError(
                "CANCELLATION_NOT_ALLOWED",
                "Order cannot be cancelled in its current state",
                status.HTTP_400_BAD_REQUEST,
            )
        await db.refresh(order)
        if order.assigned_rider_id:
            await db.execute(
                update(Rider)
                .where(
                    Rider.id == order.assigned_rider_id,
                    Rider.active_assignments_count > 0,
                )
                .values(active_assignments_count=Rider.active_assignments_count - 1)
            )
            assignment = (
                await db.execute(select(Assignment).where(Assignment.order_id == order.id))
            ).scalar_one_or_none()
            if assignment:
                assignment.status = "CANCELLED"
                assignment.completed_at = now
        pending_offers = (
            await db.execute(
                select(RiderOffer).where(
                    RiderOffer.order_id == order.id,
                    RiderOffer.status == OfferStatus.PENDING,
                )
            )
        ).scalars().all()
        for off in pending_offers:
            off.status = OfferStatus.CANCELLED
        job = (
            await db.execute(select(DispatchJob).where(DispatchJob.order_id == order.id))
        ).scalar_one_or_none()
        if job and job.status != DispatchJobStatus.ASSIGNED:
            job.status = DispatchJobStatus.CANCELLED

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=prev_status,
            to_status=target_status,
            changed_by_user_id=user.id,
            reason=reason,
        )
    )

    await db.commit()
    try:
        redis = get_redis()
        if target_status in {OrderStatus.DELIVERED, OrderStatus.CANCELLED} and order.assigned_rider_id:
            rider_row = (
                await db.execute(select(Rider).where(Rider.id == order.assigned_rider_id))
            ).scalar_one_or_none()
            if rider_row is not None:
                await redis.hset(
                    f"rider:meta:{rider_row.id}",
                    "active_assignments_count",
                    str(rider_row.active_assignments_count),
                )
        await redis.publish(
            f"track:order:{order.id}",
            json.dumps({
                "type": "status_update",
                "order_id": order.id,
                "status": order.status.value,
            }),
        )
    except Exception:
        pass
    refreshed = await _load_order(db, order.id)
    assert refreshed is not None
    return to_order_response(refreshed)

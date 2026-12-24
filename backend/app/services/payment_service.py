import hashlib
import hmac
import json
import time

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.order import Order
from app.models.payment import Payment, PaymentEvent
from app.models.user import User, UserRole
from app.schemas.payment import PaymentWebhookEvent


def parse_and_verify_signature(raw_body: bytes, signature_header: str | None) -> None:
    if not signature_header:
        raise AppError("MISSING_SIGNATURE", "X-Signature header is required", status.HTTP_401_UNAUTHORIZED)

    parts: dict[str, str] = {}
    for segment in signature_header.split(","):
        if "=" in segment:
            k, v = segment.strip().split("=", 1)
            parts[k.strip()] = v.strip()

    ts_str = parts.get("t")
    v1_sig = parts.get("v1")
    if not ts_str or not v1_sig:
        raise AppError("INVALID_SIGNATURE_FORMAT", "Malformed X-Signature header", status.HTTP_401_UNAUTHORIZED)

    try:
        timestamp = int(ts_str)
    except ValueError:
        raise AppError("INVALID_SIGNATURE_TIMESTAMP", "Invalid timestamp in X-Signature", status.HTTP_401_UNAUTHORIZED)

    settings = get_settings()
    now = int(time.time())
    if abs(now - timestamp) > settings.PAYMENT_WEBHOOK_TOLERANCE_SECONDS:
        raise AppError(
            "WEBHOOK_TIMESTAMP_EXPIRED",
            "Webhook timestamp is outside the allowed tolerance window",
            status.HTTP_400_BAD_REQUEST,
        )

    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    expected_sig = hmac.new(
        settings.PAYMENT_WEBHOOK_SECRET.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_sig, v1_sig):
        raise AppError("INVALID_WEBHOOK_SIGNATURE", "Webhook signature verification failed", status.HTTP_401_UNAUTHORIZED)


def generate_webhook_signature(raw_body: bytes, timestamp: int | None = None) -> str:
    settings = get_settings()
    ts = timestamp if timestamp is not None else int(time.time())
    signed_payload = f"{ts}.".encode("utf-8") + raw_body
    sig = hmac.new(
        settings.PAYMENT_WEBHOOK_SECRET.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    return f"t={ts},v1={sig}"


async def process_payment_webhook(
    db: AsyncSession,
    raw_body: bytes,
    signature_header: str | None,
) -> dict[str, str]:
    parse_and_verify_signature(raw_body, signature_header)

    try:
        event = PaymentWebhookEvent.model_validate_json(raw_body)
    except Exception as exc:
        raise AppError("INVALID_WEBHOOK_PAYLOAD", f"Invalid webhook JSON: {exc}", status.HTTP_400_BAD_REQUEST)

    existing_event = (
        await db.execute(select(PaymentEvent).where(PaymentEvent.event_id == event.id))
    ).scalar_one_or_none()
    if existing_event is not None:
        return {"status": "already_processed", "event_id": event.id}

    order = (
        await db.execute(select(Order).where(Order.id == event.data.order_id).with_for_update())
    ).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Referenced order not found", status.HTTP_404_NOT_FOUND)

    amount_cents = round(event.data.amount * 100)
    if amount_cents != order.total_cents:
        raise AppError(
            "PAYMENT_AMOUNT_MISMATCH",
            f"Payment amount {amount_cents} cents does not match order total {order.total_cents} cents",
            status.HTTP_400_BAD_REQUEST,
        )

    payment = (
        await db.execute(select(Payment).where(Payment.order_id == order.id).with_for_update())
    ).scalar_one_or_none()

    if event.type == "payment.succeeded":
        order.payment_status = "SUCCEEDED"
        if payment is not None:
            payment.status = "SUCCEEDED"
            payment.provider_event_id = event.id
    elif event.type == "payment.failed":
        order.payment_status = "FAILED"
        if payment is not None:
            payment.status = "FAILED"
            payment.provider_event_id = event.id

    db.add(
        PaymentEvent(
            event_id=event.id,
            event_type=event.type,
            order_id=order.id,
            amount_cents=amount_cents,
            raw_payload=raw_body.decode("utf-8"),
        )
    )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {"status": "already_processed", "event_id": event.id}

    return {"status": "processed", "event_id": event.id, "order_id": order.id}


async def trigger_mock_payment(
    db: AsyncSession,
    order_id: str,
    user: User,
) -> dict[str, str]:
    order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)

    if user.role != UserRole.ADMIN:
        if not user.customer_profile or order.customer_id != user.customer_profile.id:
            raise AppError("FORBIDDEN", "You can only pay for your own orders", status.HTTP_403_FORBIDDEN)

    event_payload = {
        "id": f"evt_mock_{order.id}",
        "type": "payment.succeeded",
        "data": {
            "order_id": order.id,
            "amount": round(order.total_cents / 100.0, 2),
        },
    }
    raw_body = json.dumps(event_payload).encode("utf-8")
    sig = generate_webhook_signature(raw_body)
    return await process_payment_webhook(db, raw_body, sig)

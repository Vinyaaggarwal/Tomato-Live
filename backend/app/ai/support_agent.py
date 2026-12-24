import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
import redis.asyncio as aioredis
from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.base import utcnow
from app.models.dispatch import DispatchJob
from app.models.order import Order, OrderStatus
from app.models.payment import Payment
from app.models.support import DelayClassification, DelayReason
from app.models.user import User
from app.services.order_service import _authorize_order_view
from app.services.tracking_service import build_tracking_snapshot

logger = logging.getLogger(__name__)

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": "Retrieve order status, total, timestamps, and delivery address for an order.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_tracking",
            "description": "Retrieve live rider assignment, coordinates, and approximate ETA for an order.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_payment_status",
            "description": "Retrieve payment status and amount for an order.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_delay_reason",
            "description": "Classify and retrieve the delay reason for an order based on timestamps and dispatch state.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
]


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def _load_authorized_order(db: AsyncSession, order_id: str, user: User) -> Order:
    order = (await db.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if order is None:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)
    _authorize_order_view(order, user)
    return order


async def tool_get_order_details(db: AsyncSession, order_id: str, user: User) -> dict[str, Any]:
    order = await _load_authorized_order(db, order_id, user)
    return {
        "order_id": order.id,
        "status": order.status.value,
        "payment_status": order.payment_status,
        "total": round(order.total_cents / 100.0, 2),
        "delivery_address": order.delivery_address,
        "created_at": order.created_at.isoformat(),
        "ready_at": order.ready_at.isoformat() if order.ready_at else None,
        "picked_up_at": order.picked_up_at.isoformat() if order.picked_up_at else None,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
    }


async def tool_get_order_tracking(
    db: AsyncSession, redis: aioredis.Redis, order_id: str, user: User
) -> dict[str, Any]:
    order = await _load_authorized_order(db, order_id, user)
    return await build_tracking_snapshot(db, redis, order)


async def tool_get_order_payment_status(db: AsyncSession, order_id: str, user: User) -> dict[str, Any]:
    order = await _load_authorized_order(db, order_id, user)
    payment = (await db.execute(select(Payment).where(Payment.order_id == order.id))).scalar_one_or_none()
    return {
        "order_id": order.id,
        "payment_status": payment.status if payment else order.payment_status,
        "amount": round((payment.amount_cents if payment else order.total_cents) / 100.0, 2),
    }


async def tool_get_order_delay_reason(db: AsyncSession, order_id: str, user: User) -> dict[str, Any]:
    order = await _load_authorized_order(db, order_id, user)
    now = utcnow()
    reason = DelayReason.UNKNOWN
    details = "No specific delay detected from current timestamps."

    elapsed_minutes = (now - _ensure_aware(order.created_at)).total_seconds() / 60.0

    if order.status in {OrderStatus.PLACED, OrderStatus.ACCEPTED} and elapsed_minutes > 15:
        reason = DelayReason.RESTAURANT_PREPARATION_DELAY
        details = f"Order has been in {order.status.value} state for {elapsed_minutes:.1f} minutes."
    elif order.status == OrderStatus.READY and order.assigned_rider_id is None:
        job = (await db.execute(select(DispatchJob).where(DispatchJob.order_id == order.id))).scalar_one_or_none()
        if job and job.last_error == "NO_ELIGIBLE_RIDER_AVAILABLE":
            reason = DelayReason.NO_RIDER_AVAILABLE
            details = "Order is ready, but no eligible online rider is currently available."
        elif order.ready_at and (now - _ensure_aware(order.ready_at)).total_seconds() > 180:
            reason = DelayReason.NO_RIDER_AVAILABLE
            details = "Order has been waiting for rider assignment for over 3 minutes."
    elif order.status == OrderStatus.READY and order.assigned_rider_id is not None:
        if order.ready_at and (now - _ensure_aware(order.ready_at)).total_seconds() > 600:
            reason = DelayReason.RIDER_PICKUP_DELAY
            details = "Rider is assigned, but pickup has been pending for over 10 minutes."
    elif order.status == OrderStatus.PICKED_UP and order.picked_up_at:
        transit_mins = (now - _ensure_aware(order.picked_up_at)).total_seconds() / 60.0
        if transit_mins > 30:
            reason = DelayReason.DELIVERY_DELAY
            details = f"Order has been in transit for {transit_mins:.1f} minutes."

    db.add(DelayClassification(order_id=order.id, reason=reason, details=details))
    await db.commit()
    return {"order_id": order.id, "delay_reason": reason.value, "details": details}


async def _execute_tool(
    name: str,
    args: dict[str, Any],
    db: AsyncSession,
    redis: aioredis.Redis,
    user: User,
) -> dict[str, Any]:
    order_id = str(args.get("order_id", ""))
    if name == "get_order_details":
        return await tool_get_order_details(db, order_id, user)
    if name == "get_order_tracking":
        return await tool_get_order_tracking(db, redis, order_id, user)
    if name == "get_order_payment_status":
        return await tool_get_order_payment_status(db, order_id, user)
    if name == "get_order_delay_reason":
        return await tool_get_order_delay_reason(db, order_id, user)
    return {"error": f"Unknown tool: {name}"}


def _build_grounded_fallback_answer(
    question: str,
    details: dict[str, Any],
    tracking: dict[str, Any],
    payment: dict[str, Any],
    delay: dict[str, Any],
) -> str:
    status_val = details.get("status", "UNKNOWN")
    eta = tracking.get("eta_minutes")
    rider_name = tracking.get("rider_name")
    rider_lat = tracking.get("rider_lat")
    rider_lng = tracking.get("rider_lng")
    delay_reason = delay.get("delay_reason", "UNKNOWN")

    parts = [f"Your order ({details.get('order_id')}) is currently **{status_val}** (payment: {payment.get('payment_status')})."]
    if rider_name:
        if rider_lat is not None and rider_lng is not None:
            parts.append(f"Assigned rider: {rider_name} at ({rider_lat:.4f}, {rider_lng:.4f}).")
        else:
            parts.append(f"Assigned rider: {rider_name} (live coordinates unavailable).")
    else:
        parts.append("No rider is assigned yet.")

    if eta is not None and status_val not in {"DELIVERED", "CANCELLED"}:
        parts.append(f"Approximate ETA: {eta} minutes.")
    if "late" in question.lower() or "delay" in question.lower() or delay_reason != "UNKNOWN":
        parts.append(f"Delay classification: {delay_reason} — {delay.get('details')}")
    return " ".join(parts)


async def ask_support(
    db: AsyncSession,
    redis: aioredis.Redis,
    user: User,
    order_id: str,
    question: str,
) -> dict[str, Any]:
    # Enforce ownership upfront before invoking any tools or LLM
    await _load_authorized_order(db, order_id, user)

    settings = get_settings()
    tools_called: list[str] = []

    if settings.LLM_API_KEY:
        try:
            messages: list[dict[str, Any]] = [
                {
                    "role": "system",
                    "content": (
                        "You are Tomato Live's customer support assistant. "
                        "Always call the provided tools to inspect real order data before answering. "
                        "Never invent statuses, rider locations, ETAs, or delay reasons. "
                        "If data is missing or unknown, state that explicitly."
                    ),
                },
                {"role": "user", "content": f"Order ID: {order_id}\nQuestion: {question}"},
            ]
            async with httpx.AsyncClient(timeout=20.0) as http:
                for _ in range(4):
                    resp = await http.post(
                        f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                        json={
                            "model": settings.LLM_MODEL,
                            "messages": messages,
                            "tools": TOOL_DEFINITIONS,
                            "tool_choice": "auto",
                        },
                    )
                    resp.raise_for_status()
                    choice = resp.json()["choices"][0]["message"]
                    tool_calls = choice.get("tool_calls") or []
                    if not tool_calls:
                        delay_info = await tool_get_order_delay_reason(db, order_id, user)
                        return {
                            "order_id": order_id,
                            "answer": choice.get("content") or "Unable to generate a response.",
                            "delay_reason": delay_info["delay_reason"],
                            "tools_called": tools_called,
                        }
                    messages.append(choice)
                    for tc in tool_calls:
                        fn_name = tc["function"]["name"]
                        fn_args = json.loads(tc["function"].get("arguments") or "{}")
                        fn_args["order_id"] = order_id  # Pin order_id to authorized order
                        tools_called.append(fn_name)
                        result = await _execute_tool(fn_name, fn_args, db, redis, user)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc["id"],
                            "content": json.dumps(result),
                        })
        except Exception as exc:
            logger.warning("LLM provider call failed, using grounded tool fallback: %s", exc)

    # Grounded tool-execution path (also used when LLM_API_KEY is unset or provider fails)
    details = await tool_get_order_details(db, order_id, user)
    tracking = await tool_get_order_tracking(db, redis, order_id, user)
    payment = await tool_get_order_payment_status(db, order_id, user)
    delay = await tool_get_order_delay_reason(db, order_id, user)
    tools_called.extend([
        "get_order_details",
        "get_order_tracking",
        "get_order_payment_status",
        "get_order_delay_reason",
    ])
    answer = _build_grounded_fallback_answer(question, details, tracking, payment, delay)
    return {
        "order_id": order_id,
        "answer": answer,
        "delay_reason": delay["delay_reason"],
        "tools_called": tools_called,
    }

import asyncio
import json
import time

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OutboxEvent
from app.services.payment_service import generate_webhook_signature


async def _setup_actors(client: AsyncClient) -> dict:
    resp = await client.post(
        "/api/eval/actors",
        json={"riders": 1, "restaurants": 1, "customers": 2, "rider_capacity": 2},
    )
    assert resp.status_code == 201
    data = resp.json()
    rest_id = data["restaurants"][0]["id"]
    rest_detail = await client.get(f"/api/restaurants/{rest_id}")
    menu_item_id = rest_detail.json()["menu_items"][0]["id"]
    return {
        "customer_token": data["customers"][0]["token"],
        "other_customer_token": data["customers"][1]["token"],
        "restaurant_id": rest_id,
        "restaurant_token": data["restaurants"][0]["token"],
        "rider_id": data["riders"][0]["id"],
        "rider_token": data["riders"][0]["token"],
        "menu_item_id": menu_item_id,
    }


@pytest.mark.asyncio
async def test_idempotent_order_creation_and_conflict(client: AsyncClient) -> None:
    actors = await _setup_actors(client)
    payload = {
        "restaurant_id": actors["restaurant_id"],
        "items": [{"menu_item_id": actors["menu_item_id"], "quantity": 2}],
    }

    # Missing Idempotency-Key -> 400
    no_key = await client.post(
        "/api/orders",
        json=payload,
        headers={"Authorization": f"Bearer {actors['customer_token']}"},
    )
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "MISSING_IDEMPOTENCY_KEY"

    # First creation -> 201
    first = await client.post(
        "/api/orders",
        json=payload,
        headers={
            "Authorization": f"Bearer {actors['customer_token']}",
            "Idempotency-Key": "idem-key-1",
        },
    )
    assert first.status_code == 201
    order_id = first.json()["id"]
    assert first.json()["status"] == "PLACED"
    assert first.json()["total"] == 500.0

    # Repeat identical request -> 200 with same order id
    repeat = await client.post(
        "/api/orders",
        json=payload,
        headers={
            "Authorization": f"Bearer {actors['customer_token']}",
            "Idempotency-Key": "idem-key-1",
        },
    )
    assert repeat.status_code == 200
    assert repeat.json()["id"] == order_id

    # Same key with different payload -> 409
    diff_payload = {
        "restaurant_id": actors["restaurant_id"],
        "items": [{"menu_item_id": actors["menu_item_id"], "quantity": 3}],
    }
    conflict = await client.post(
        "/api/orders",
        json=diff_payload,
        headers={
            "Authorization": f"Bearer {actors['customer_token']}",
            "Idempotency-Key": "idem-key-1",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


@pytest.mark.asyncio
async def test_concurrent_duplicate_order_requests(client: AsyncClient, db_session: AsyncSession) -> None:
    actors = await _setup_actors(client)
    payload = {
        "restaurant_id": actors["restaurant_id"],
        "items": [{"menu_item_id": actors["menu_item_id"], "quantity": 1}],
    }
    headers = {
        "Authorization": f"Bearer {actors['customer_token']}",
        "Idempotency-Key": "concurrent-key-99",
    }

    responses = await asyncio.gather(
        client.post("/api/orders", json=payload, headers=headers),
        client.post("/api/orders", json=payload, headers=headers),
        client.post("/api/orders", json=payload, headers=headers),
    )
    order_ids = {r.json()["id"] for r in responses}
    assert len(order_ids) == 1

    orders_in_db = (await db_session.execute(select(Order))).scalars().all()
    assert len(orders_in_db) == 1


@pytest.mark.asyncio
async def test_payment_webhook_validation_and_idempotency(client: AsyncClient) -> None:
    actors = await _setup_actors(client)
    order_resp = await client.post(
        "/api/orders",
        json={
            "restaurant_id": actors["restaurant_id"],
            "items": [{"menu_item_id": actors["menu_item_id"], "quantity": 2}],
        },
        headers={
            "Authorization": f"Bearer {actors['customer_token']}",
            "Idempotency-Key": "pay-order-1",
        },
    )
    order_id = order_resp.json()["id"]

    # Restaurant cannot accept before payment succeeds
    unpaid_accept = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "ACCEPTED"},
        headers={"Authorization": f"Bearer {actors['restaurant_token']}"},
    )
    assert unpaid_accept.status_code == 400
    assert unpaid_accept.json()["error"]["code"] == "PAYMENT_REQUIRED"

    event_body = json.dumps({
        "id": "evt_test_123",
        "type": "payment.succeeded",
        "data": {"order_id": order_id, "amount": 500},
    }).encode("utf-8")

    # Invalid signature -> 401
    bad_sig = await client.post(
        "/api/payments/webhook",
        content=event_body,
        headers={"X-Signature": f"t={int(time.time())},v1=deadbeef", "Content-Type": "application/json"},
    )
    assert bad_sig.status_code == 401
    assert bad_sig.json()["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"

    # Expired timestamp -> 400
    old_ts = int(time.time()) - 1000
    old_sig = generate_webhook_signature(event_body, timestamp=old_ts)
    expired_resp = await client.post(
        "/api/payments/webhook",
        content=event_body,
        headers={"X-Signature": old_sig, "Content-Type": "application/json"},
    )
    assert expired_resp.status_code == 400
    assert expired_resp.json()["error"]["code"] == "WEBHOOK_TIMESTAMP_EXPIRED"

    # Incorrect amount -> 400
    wrong_amt_body = json.dumps({
        "id": "evt_wrong_amt",
        "type": "payment.succeeded",
        "data": {"order_id": order_id, "amount": 100},
    }).encode("utf-8")
    wrong_amt_sig = generate_webhook_signature(wrong_amt_body)
    wrong_amt_resp = await client.post(
        "/api/payments/webhook",
        content=wrong_amt_body,
        headers={"X-Signature": wrong_amt_sig, "Content-Type": "application/json"},
    )
    assert wrong_amt_resp.status_code == 400
    assert wrong_amt_resp.json()["error"]["code"] == "PAYMENT_AMOUNT_MISMATCH"

    # Valid signature -> 200 processed
    valid_sig = generate_webhook_signature(event_body)
    ok_resp = await client.post(
        "/api/payments/webhook",
        content=event_body,
        headers={"X-Signature": valid_sig, "Content-Type": "application/json"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "processed"

    # Duplicate webhook -> 200 already_processed
    dup_resp = await client.post(
        "/api/payments/webhook",
        content=event_body,
        headers={"X-Signature": valid_sig, "Content-Type": "application/json"},
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == "already_processed"


@pytest.mark.asyncio
async def test_order_state_machine_and_cancellation(client: AsyncClient, db_session: AsyncSession) -> None:
    actors = await _setup_actors(client)
    order_resp = await client.post(
        "/api/orders",
        json={
            "restaurant_id": actors["restaurant_id"],
            "items": [{"menu_item_id": actors["menu_item_id"], "quantity": 1}],
        },
        headers={
            "Authorization": f"Bearer {actors['customer_token']}",
            "Idempotency-Key": "sm-order-1",
        },
    )
    order_id = order_resp.json()["id"]

    # Another customer cannot view the order
    other_view = await client.get(
        f"/api/orders/{order_id}",
        headers={"Authorization": f"Bearer {actors['other_customer_token']}"},
    )
    assert other_view.status_code == 403

    # Pay via mock-pay
    pay = await client.post(
        "/api/payments/mock-pay",
        json={"order_id": order_id},
        headers={"Authorization": f"Bearer {actors['customer_token']}"},
    )
    assert pay.status_code == 200

    # Illegal skip PLACED -> READY
    skip = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "READY"},
        headers={"Authorization": f"Bearer {actors['restaurant_token']}"},
    )
    assert skip.status_code == 400
    assert skip.json()["error"]["code"] == "ILLEGAL_STATE_TRANSITION"

    # PLACED -> ACCEPTED
    acc = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "ACCEPTED"},
        headers={"Authorization": f"Bearer {actors['restaurant_token']}"},
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "ACCEPTED"

    # ACCEPTED -> READY (writes OutboxEvent)
    rdy = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "READY"},
        headers={"Authorization": f"Bearer {actors['restaurant_token']}"},
    )
    assert rdy.status_code == 200
    assert rdy.json()["status"] == "READY"

    outbox = (
        await db_session.execute(
            select(OutboxEvent).where(OutboxEvent.aggregate_id == order_id)
        )
    ).scalar_one_or_none()
    assert outbox is not None
    assert outbox.event_type == "ORDER_READY_FOR_DISPATCH"

    # Customer can cancel while READY (before pickup)
    cancel = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "CANCELLED", "reason": "Changed mind"},
        headers={"Authorization": f"Bearer {actors['customer_token']}"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"

    # Cannot cancel again once CANCELLED
    cancel_again = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "CANCELLED"},
        headers={"Authorization": f"Bearer {actors['customer_token']}"},
    )
    assert cancel_again.status_code == 400
    assert cancel_again.json()["error"]["code"] == "CANCELLATION_NOT_ALLOWED"

import json
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.base import utcnow
from app.models.dispatch import OfferStatus, RiderOffer
from app.models.support import DelayClassification
from app.services.dispatch_service import process_dispatch_for_order
from app.services.tracking_service import calculate_eta_minutes
from app.models.order import OrderStatus
from tests.fake_redis import FakeRedis


async def _create_order_with_actors(client: AsyncClient) -> dict:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 1, "restaurants": 1, "customers": 2, "near": {"lat": 28.61, "lng": 77.21}},
        )
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_item_id = rest_detail["menu_items"][0]["id"]

    order_resp = await client.post(
        "/api/orders",
        json={
            "restaurant_id": rest_id,
            "items": [{"menu_item_id": menu_item_id, "quantity": 1}],
            "delivery_lat": 28.63,
            "delivery_lng": 77.23,
        },
        headers={"Authorization": f"Bearer {actors['customers'][0]['token']}", "Idempotency-Key": "track-ai-1"},
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]

    await client.post(
        "/api/payments/mock-pay",
        json={"order_id": order_id},
        headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"},
    )
    await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "ACCEPTED"},
        headers={"Authorization": f"Bearer {actors['restaurants'][0]['token']}"},
    )
    await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "READY"},
        headers={"Authorization": f"Bearer {actors['restaurants'][0]['token']}"},
    )
    return {
        "order_id": order_id,
        "customer_token": actors["customers"][0]["token"],
        "other_customer_token": actors["customers"][1]["token"],
        "restaurant_token": actors["restaurants"][0]["token"],
        "rider_id": actors["riders"][0]["id"],
        "rider_token": actors["riders"][0]["token"],
        "rest_lat": rest_detail["lat"],
        "rest_lng": rest_detail["lng"],
    }


@pytest.mark.asyncio
async def test_tracking_sse_authorization_and_eta_recalculation(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    ctx = await _create_order_with_actors(client)

    # Unauthorized customer -> 403
    unauth = await client.get(
        f"/api/orders/{ctx['order_id']}/track?once=true",
        headers={"Authorization": f"Bearer {ctx['other_customer_token']}"},
    )
    assert unauth.status_code == 403

    # Assign rider and send location update
    offer = RiderOffer(
        order_id=ctx["order_id"],
        rider_id=ctx["rider_id"],
        status=OfferStatus.PENDING,
        expires_at=utcnow() + timedelta(seconds=30),
    )
    db_session.add(offer)
    await db_session.commit()
    await client.post(
        f"/api/riders/{ctx['rider_id']}/offers/{offer.id}/accept",
        headers={"Authorization": f"Bearer {ctx['rider_token']}"},
    )
    await client.post(
        f"/api/orders/{ctx['order_id']}/status",
        json={"status": "PICKED_UP"},
        headers={"Authorization": f"Bearer {ctx['rider_token']}"},
    )

    # Rider far from customer
    await client.post(
        f"/api/riders/{ctx['rider_id']}/location",
        json={"lat": 28.60, "lng": 77.20},
        headers={"Authorization": f"Bearer {ctx['rider_token']}"},
    )
    snap1_resp = await client.get(
        f"/api/orders/{ctx['order_id']}/track?once=true",
        headers={"Authorization": f"Bearer {ctx['customer_token']}"},
    )
    assert snap1_resp.status_code == 200
    assert "text/event-stream" in snap1_resp.headers["content-type"]
    data_line = [ln for ln in snap1_resp.text.splitlines() if ln.startswith("data: ")][0]
    snap1 = json.loads(data_line[6:])
    assert snap1["rider_lat"] == 28.60
    assert snap1["eta_minutes"] > 0

    # Rider moves closer to customer (28.63, 77.23) -> ETA decreases
    await client.post(
        f"/api/riders/{ctx['rider_id']}/location",
        json={"lat": 28.628, "lng": 77.228},
        headers={"Authorization": f"Bearer {ctx['rider_token']}"},
    )
    snap2_resp = await client.get(
        f"/api/orders/{ctx['order_id']}/track?once=true&token={ctx['customer_token']}",
    )
    assert snap2_resp.status_code == 200
    snap2_line = [ln for ln in snap2_resp.text.splitlines() if ln.startswith("data: ")][0]
    snap2 = json.loads(snap2_line[6:])
    assert snap2["rider_lat"] == 28.628
    assert snap2["eta_minutes"] < snap1["eta_minutes"]

    # Direct ETA sanity check
    assert calculate_eta_minutes(OrderStatus.DELIVERED, 28.6, 77.2, 28.63, 77.23, None, None) == 0.0


@pytest.mark.asyncio
async def test_ai_support_grounded_delay_and_auth(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = await _create_order_with_actors(client)

    # Unauthorized customer -> 403
    unauth = await client.post(
        "/api/support/ask",
        json={"order_id": ctx["order_id"], "question": "Where is my order?"},
        headers={"Authorization": f"Bearer {ctx['other_customer_token']}"},
    )
    assert unauth.status_code == 403

    # Fresh order with no dispatch attempt yet -> UNKNOWN delay reason
    ask1 = await client.post(
        "/api/support/ask",
        json={"order_id": ctx["order_id"], "question": "Where is my order?"},
        headers={"Authorization": f"Bearer {ctx['customer_token']}"},
    )
    assert ask1.status_code == 200
    body1 = ask1.json()
    assert body1["delay_reason"] == "UNKNOWN"
    assert "READY" in body1["answer"]
    assert "get_order_details" in body1["tools_called"]

    # Trigger dispatch with no online riders -> sets NO_ELIGIBLE_RIDER_AVAILABLE
    await process_dispatch_for_order(db_session, fake_redis, ctx["order_id"])  # type: ignore[arg-type]

    # Also test graceful fallback when LLM_API_KEY is set to an invalid endpoint
    monkeypatch.setenv("LLM_API_KEY", "fake-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/invalid")
    get_settings.cache_clear()

    ask2 = await client.post(
        "/api/support/ask",
        json={"order_id": ctx["order_id"], "question": "Why is my order late?"},
        headers={"Authorization": f"Bearer {ctx['customer_token']}"},
    )
    assert ask2.status_code == 200
    body2 = ask2.json()
    assert body2["delay_reason"] == "NO_RIDER_AVAILABLE"
    assert "NO_RIDER_AVAILABLE" in body2["answer"]

    classifications = (
        await db_session.execute(
            select(DelayClassification).where(DelayClassification.order_id == ctx["order_id"])
        )
    ).scalars().all()
    assert len(classifications) >= 2

    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

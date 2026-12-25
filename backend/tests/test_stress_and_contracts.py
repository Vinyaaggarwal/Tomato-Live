import asyncio
import time
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utcnow
from app.models.dispatch import Assignment, DispatchJob, DispatchJobStatus, OfferStatus, RiderOffer
from app.models.order import Order, OrderStatus, OutboxEvent
from app.models.rider import Rider
from app.services.dispatch_service import (
    process_dispatch_for_order,
    publish_pending_outbox_events,
    recover_pending_dispatch_jobs,
)
from app.services.location_service import RIDERS_GEO_KEY, RIDER_META_PREFIX, find_nearby_online_riders
from tests.fake_redis import FakeRedis


async def _make_ready_order(
    client: AsyncClient,
    cust_token: str,
    rest_id: str,
    rest_token: str,
    menu_item_id: str,
    idem_key: str,
) -> str:
    r = await client.post(
        "/api/orders",
        json={"restaurant_id": rest_id, "items": [{"menu_item_id": menu_item_id, "quantity": 1}]},
        headers={"Authorization": f"Bearer {cust_token}", "Idempotency-Key": idem_key},
    )
    assert r.status_code in (200, 201)
    oid = r.json()["id"]
    p = await client.post("/api/payments/mock-pay", json={"order_id": oid}, headers={"Authorization": f"Bearer {cust_token}"})
    assert p.status_code == 200
    a = await client.post(f"/api/orders/{oid}/status", json={"status": "ACCEPTED"}, headers={"Authorization": f"Bearer {rest_token}"})
    assert a.status_code == 200
    rdy = await client.post(f"/api/orders/{oid}/status", json={"status": "READY"}, headers={"Authorization": f"Bearer {rest_token}"})
    assert rdy.status_code == 200
    return oid


@pytest.mark.asyncio
async def test_stress_10x_concurrent_idempotency(client: AsyncClient, db_session: AsyncSession) -> None:
    actors = (await client.post("/api/eval/actors", json={"riders": 0, "restaurants": 1, "customers": 1})).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    cust_token = actors["customers"][0]["token"]

    payload = {"restaurant_id": rest_id, "items": [{"menu_item_id": menu_id, "quantity": 2}]}
    headers = {"Authorization": f"Bearer {cust_token}", "Idempotency-Key": "stress-idem-10x"}

    resps = await asyncio.gather(*[client.post("/api/orders", json=payload, headers=headers) for _ in range(10)])
    ids = {r.json()["id"] for r in resps}
    assert len(ids) == 1
    orders = (await db_session.execute(select(Order))).scalars().all()
    assert len(orders) == 1


@pytest.mark.asyncio
async def test_stress_5_riders_competing_for_one_order(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (await client.post("/api/eval/actors", json={"riders": 5, "restaurants": 1, "customers": 1})).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    oid = await _make_ready_order(client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, "race-5r")

    offers = []
    for r in actors["riders"]:
        off = RiderOffer(order_id=oid, rider_id=r["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30))
        db_session.add(off)
        offers.append((r, off))
    await db_session.commit()

    resps = await asyncio.gather(*[
        client.post(f"/api/riders/{r['id']}/offers/{off.id}/accept", headers={"Authorization": f"Bearer {r['token']}"})
        for r, off in offers
    ])
    assert sum(1 for r in resps if r.status_code == 200) == 1
    assert sum(1 for r in resps if r.status_code == 409) == 4
    assignments = (await db_session.execute(select(Assignment).where(Assignment.order_id == oid))).scalars().all()
    assert len(assignments) == 1


@pytest.mark.asyncio
async def test_stress_5_orders_competing_for_one_rider_capacity_2_and_release(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 1, "customers": 1, "rider_capacity": 2})
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    rider = actors["riders"][0]

    order_ids = []
    offers = []
    for i in range(5):
        oid = await _make_ready_order(
            client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, f"cap5-{i}"
        )
        order_ids.append(oid)
        off = RiderOffer(order_id=oid, rider_id=rider["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30))
        db_session.add(off)
        offers.append(off)
    await db_session.commit()

    resps = await asyncio.gather(*[
        client.post(f"/api/riders/{rider['id']}/offers/{off.id}/accept", headers={"Authorization": f"Bearer {rider['token']}"})
        for off in offers
    ])
    accepted_orders = [r.json()["order_id"] for r in resps if r.status_code == 200]
    assert len(accepted_orders) == 2

    rider_row = (await db_session.execute(select(Rider).where(Rider.id == rider["id"]))).scalar_one()
    assert rider_row.active_assignments_count == 2

    # Release 1 via delivery, 1 via eligible cancellation (before pickup)
    await client.post(f"/api/orders/{accepted_orders[0]}/status", json={"status": "PICKED_UP"}, headers={"Authorization": f"Bearer {rider['token']}"})
    await client.post(f"/api/orders/{accepted_orders[0]}/status", json={"status": "DELIVERED"}, headers={"Authorization": f"Bearer {rider['token']}"})
    await client.post(f"/api/orders/{accepted_orders[1]}/status", json={"status": "CANCELLED"}, headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"})

    await db_session.refresh(rider_row)
    assert rider_row.active_assignments_count == 0


@pytest.mark.asyncio
async def test_concurrent_cancellation_and_offer_acceptance(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 1, "customers": 1})).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    rider = actors["riders"][0]
    oid = await _make_ready_order(client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, "cancel-race")

    off = RiderOffer(order_id=oid, rider_id=rider["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30))
    db_session.add(off)
    await db_session.commit()

    accept_resp, cancel_resp = await asyncio.gather(
        client.post(f"/api/riders/{rider['id']}/offers/{off.id}/accept", headers={"Authorization": f"Bearer {rider['token']}"}),
        client.post(f"/api/orders/{oid}/status", json={"status": "CANCELLED"}, headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"}),
    )
    assert cancel_resp.status_code == 200
    # Either accept lost (409) or accept won and cancel immediately released rider capacity
    rider_row = (await db_session.execute(select(Rider).where(Rider.id == rider["id"]))).scalar_one()
    order_row = (await db_session.execute(select(Order).where(Order.id == oid))).scalar_one()
    assert order_row.status == OrderStatus.CANCELLED
    assert rider_row.active_assignments_count == 0
    assert accept_resp.status_code in (200, 409)


@pytest.mark.asyncio
async def test_stale_geo_cleanup_outbox_and_ai_questions(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (await client.post("/api/eval/actors", json={"riders": 2, "restaurants": 1, "customers": 1})).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_id = rest_detail["menu_items"][0]["id"]
    r_stale, r_fresh = actors["riders"][0], actors["riders"][1]

    await client.post(f"/api/riders/{r_stale['id']}/location", json={"lat": rest_detail["lat"], "lng": rest_detail["lng"]}, headers={"Authorization": f"Bearer {r_stale['token']}"})
    await client.post(f"/api/riders/{r_fresh['id']}/location", json={"lat": rest_detail["lat"], "lng": rest_detail["lng"]}, headers={"Authorization": f"Bearer {r_fresh['token']}"})
    await fake_redis.hset(f"{RIDER_META_PREFIX}{r_stale['id']}", "last_seen_at", str(int(time.time()) - 120))

    nearby = await find_nearby_online_riders(fake_redis, rest_detail["lat"], rest_detail["lng"], 5.0)  # type: ignore[arg-type]
    assert [rid for rid, _ in nearby] == [r_fresh["id"]]
    # Stale GEO entry was cleaned up from riders:geo
    assert r_stale["id"] not in fake_redis._geo[RIDERS_GEO_KEY]

    # Outbox recovery -> Stream -> Dispatch
    oid = await _make_ready_order(client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, "outbox-rec")
    unpub = (await db_session.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == oid, OutboxEvent.published_at.is_(None)))).scalars().all()
    assert len(unpub) == 1
    assert await publish_pending_outbox_events(db_session, fake_redis) == 1  # type: ignore[arg-type]
    assert await recover_pending_dispatch_jobs(db_session, fake_redis) == 1  # type: ignore[arg-type]

    # All 4 AI support questions
    for q in [
        "Where is my order?",
        "Why is my order late?",
        "When will my order arrive?",
        "Has my order been picked up?",
    ]:
        ans = await client.post(
            "/api/support/ask",
            json={"order_id": oid, "question": q},
            headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"},
        )
        assert ans.status_code == 200
        assert ans.json()["order_id"] == oid
        assert len(ans.json()["tools_called"]) >= 1

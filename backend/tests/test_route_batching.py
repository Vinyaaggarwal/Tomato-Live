import asyncio
import json
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.base import utcnow
from app.models.dispatch import Assignment, OfferStatus, RiderOffer
from app.models.restaurant import Restaurant
from app.models.rider import Rider
from app.services.batch_service import evaluate_batch_compatibility
from app.services.dispatch_service import process_dispatch_for_order
from tests.fake_redis import FakeRedis


async def _create_ready_order_at(
    client: AsyncClient,
    cust_token: str,
    rest_id: str,
    rest_token: str,
    menu_item_id: str,
    delivery_lat: float,
    delivery_lng: float,
    idem_key: str,
) -> str:
    r = await client.post(
        "/api/orders",
        json={
            "restaurant_id": rest_id,
            "items": [{"menu_item_id": menu_item_id, "quantity": 1}],
            "delivery_lat": delivery_lat,
            "delivery_lng": delivery_lng,
        },
        headers={"Authorization": f"Bearer {cust_token}", "Idempotency-Key": idem_key},
    )
    assert r.status_code == 201
    oid = r.json()["id"]
    await client.post("/api/payments/mock-pay", json={"order_id": oid}, headers={"Authorization": f"Bearer {cust_token}"})
    await client.post(f"/api/orders/{oid}/status", json={"status": "ACCEPTED"}, headers={"Authorization": f"Bearer {rest_token}"})
    await client.post(f"/api/orders/{oid}/status", json={"status": "READY"}, headers={"Authorization": f"Bearer {rest_token}"})
    return oid


@pytest.mark.asyncio
async def test_route_batching_compatible_vs_incompatible_and_detour(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 1, "restaurants": 2, "customers": 1, "rider_capacity": 2},
        )
    ).json()
    rest1_id = actors["restaurants"][0]["id"]
    rest2_id = actors["restaurants"][1]["id"]

    # Place rest1 at (28.61, 77.21) and rest2 nearby at (28.612, 77.212) (~0.3km apart)
    r1_row = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest1_id))).scalar_one()
    r1_row.lat, r1_row.lng = 28.610, 77.210
    r2_row = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest2_id))).scalar_one()
    r2_row.lat, r2_row.lng = 28.612, 77.212
    await db_session.commit()

    m1 = (await client.get(f"/api/restaurants/{rest1_id}")).json()["menu_items"][0]["id"]
    m2 = (await client.get(f"/api/restaurants/{rest2_id}")).json()["menu_items"][0]["id"]
    rider = actors["riders"][0]

    await client.post(
        f"/api/riders/{rider['id']}/location",
        json={"lat": 28.610, "lng": 77.210},
        headers={"Authorization": f"Bearer {rider['token']}"},
    )

    # Order 1: Northbound (28.65, 77.21)
    o1 = await _create_ready_order_at(
        client, actors["customers"][0]["token"], rest1_id, actors["restaurants"][0]["token"], m1, 28.650, 77.210, "batch-1"
    )
    off1 = await process_dispatch_for_order(db_session, fake_redis, o1)  # type: ignore[arg-type]
    assert off1 is not None
    acc1 = await client.post(
        f"/api/riders/{rider['id']}/offers/{off1.id}/accept",
        headers={"Authorization": f"Bearer {rider['token']}"},
    )
    assert acc1.status_code == 200

    # Order 2 (excessive detour): Southbound opposite direction (28.53, 77.21) -> rejected from batching
    o_opp = await _create_ready_order_at(
        client, actors["customers"][0]["token"], rest2_id, actors["restaurants"][1]["token"], m2, 28.530, 77.210, "batch-opp"
    )
    off_opp = await process_dispatch_for_order(db_session, fake_redis, o_opp)  # type: ignore[arg-type]
    assert off_opp is None

    # Order 3 (compatible): Northbound same direction (28.66, 77.21) -> batched onto same rider!
    o_comp = await _create_ready_order_at(
        client, actors["customers"][0]["token"], rest2_id, actors["restaurants"][1]["token"], m2, 28.660, 77.210, "batch-comp"
    )
    off_comp = await process_dispatch_for_order(db_session, fake_redis, o_comp)  # type: ignore[arg-type]
    assert off_comp is not None
    assert off_comp.rider_id == rider["id"]
    acc2 = await client.post(
        f"/api/riders/{rider['id']}/offers/{off_comp.id}/accept",
        headers={"Authorization": f"Bearer {rider['token']}"},
    )
    assert acc2.status_code == 200

    rider_row = (await db_session.execute(select(Rider).where(Rider.id == rider["id"]))).scalar_one()
    assert rider_row.active_assignments_count == 2

    # Independent SSE tracking and ETA for both orders
    t1 = await client.get(f"/api/orders/{o1}/track?once=true", headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"})
    t2 = await client.get(f"/api/orders/{o_comp}/track?once=true", headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"})
    assert t1.status_code == 200 and t2.status_code == 200
    snap1 = json.loads([l for l in t1.text.splitlines() if l.startswith("data: ")][0][6:])
    snap2 = json.loads([l for l in t2.text.splitlines() if l.startswith("data: ")][0][6:])
    assert snap1["order_id"] == o1 and snap2["order_id"] == o_comp
    assert snap1["eta_minutes"] != snap2["eta_minutes"]

    # Complete order 1 and cancel order 3 (still READY) -> capacity returns to 0
    await client.post(f"/api/orders/{o1}/status", json={"status": "PICKED_UP"}, headers={"Authorization": f"Bearer {rider['token']}"})
    await client.post(f"/api/orders/{o1}/status", json={"status": "DELIVERED"}, headers={"Authorization": f"Bearer {rider['token']}"})
    await client.post(f"/api/orders/{o_comp}/status", json={"status": "CANCELLED"}, headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"})

    await db_session.refresh(rider_row)
    assert rider_row.active_assignments_count == 0


@pytest.mark.asyncio
async def test_batch_pickup_too_far_and_capacity_1_and_expiry(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 2, "restaurants": 2, "customers": 1, "rider_capacity": 1},
        )
    ).json()
    rest1_id = actors["restaurants"][0]["id"]
    rest2_id = actors["restaurants"][1]["id"]
    r1_row = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest1_id))).scalar_one()
    r1_row.lat, r1_row.lng = 28.610, 77.210
    r2_row = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest2_id))).scalar_one()
    r2_row.lat, r2_row.lng = 28.660, 77.210  # ~5.5km apart (> 2km pickup limit)
    await db_session.commit()

    m1 = (await client.get(f"/api/restaurants/{rest1_id}")).json()["menu_items"][0]["id"]
    m2 = (await client.get(f"/api/restaurants/{rest2_id}")).json()["menu_items"][0]["id"]
    rider1 = actors["riders"][0]
    rider2 = actors["riders"][1]

    await client.post(f"/api/riders/{rider1['id']}/location", json={"lat": 28.610, "lng": 77.210}, headers={"Authorization": f"Bearer {rider1['token']}"})

    o1 = await _create_ready_order_at(client, actors["customers"][0]["token"], rest1_id, actors["restaurants"][0]["token"], m1, 28.63, 77.21, "cap1-a")
    o2 = await _create_ready_order_at(client, actors["customers"][0]["token"], rest2_id, actors["restaurants"][1]["token"], m2, 28.68, 77.21, "cap1-b")

    # Direct evaluator check: pickup too far
    from app.models.order import Order
    o1_row = (await db_session.execute(select(Order).where(Order.id == o1))).scalar_one()
    o2_row = (await db_session.execute(select(Order).where(Order.id == o2))).scalar_one()
    ev = evaluate_batch_compatibility((28.61, 77.21), o1_row, r1_row, o2_row, r2_row)
    assert ev.compatible is False
    assert ev.reason == "PICKUP_TOO_FAR"

    # Capacity of 1 prevents 2nd assignment; concurrent accept by two riders on o1 yields 1 assignment
    off_a = RiderOffer(order_id=o1, rider_id=rider1["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30))
    off_b = RiderOffer(order_id=o1, rider_id=rider2["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30))
    off_exp = RiderOffer(order_id=o2, rider_id=rider1["id"], status=OfferStatus.PENDING, expires_at=utcnow() - timedelta(seconds=5))
    db_session.add_all([off_a, off_b, off_exp])
    await db_session.commit()

    res_a, res_b = await asyncio.gather(
        client.post(f"/api/riders/{rider1['id']}/offers/{off_a.id}/accept", headers={"Authorization": f"Bearer {rider1['token']}"}),
        client.post(f"/api/riders/{rider2['id']}/offers/{off_b.id}/accept", headers={"Authorization": f"Bearer {rider2['token']}"}),
    )
    assert sorted([res_a.status_code, res_b.status_code]) == [200, 409]
    assert len((await db_session.execute(select(Assignment).where(Assignment.order_id == o1))).scalars().all()) == 1

    # Expired batch offer rejected with 410
    exp_resp = await client.post(
        f"/api/riders/{rider1['id']}/offers/{off_exp.id}/accept",
        headers={"Authorization": f"Bearer {rider1['token']}"},
    )
    assert exp_resp.status_code == 410

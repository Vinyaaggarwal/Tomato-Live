import asyncio
import time
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utcnow
from app.models.dispatch import Assignment, DispatchJob, DispatchJobStatus, OfferStatus, RiderOffer
from app.models.order import Order, OrderStatus
from app.models.rider import Rider
from app.services.dispatch_service import (
    expire_stale_offers,
    process_dispatch_for_order,
    publish_pending_outbox_events,
    recover_pending_dispatch_jobs,
)
from app.services.location_service import RIDER_META_PREFIX
from tests.fake_redis import FakeRedis


async def _create_ready_order(
    client: AsyncClient,
    customer_token: str,
    restaurant_id: str,
    restaurant_token: str,
    menu_item_id: str,
    idem_key: str,
) -> str:
    order_resp = await client.post(
        "/api/orders",
        json={
            "restaurant_id": restaurant_id,
            "items": [{"menu_item_id": menu_item_id, "quantity": 1}],
        },
        headers={"Authorization": f"Bearer {customer_token}", "Idempotency-Key": idem_key},
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]

    pay = await client.post(
        "/api/payments/mock-pay",
        json={"order_id": order_id},
        headers={"Authorization": f"Bearer {customer_token}"},
    )
    assert pay.status_code == 200

    acc = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "ACCEPTED"},
        headers={"Authorization": f"Bearer {restaurant_token}"},
    )
    assert acc.status_code == 200

    rdy = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "READY"},
        headers={"Authorization": f"Bearer {restaurant_token}"},
    )
    assert rdy.status_code == 200
    return order_id


@pytest.mark.asyncio
async def test_two_riders_accepting_same_order(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 2, "restaurants": 1, "customers": 1, "rider_capacity": 2},
        )
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_item_id = rest_detail["menu_items"][0]["id"]

    order_id = await _create_ready_order(
        client,
        actors["customers"][0]["token"],
        rest_id,
        actors["restaurants"][0]["token"],
        menu_item_id,
        "race-order-1",
    )

    r1 = actors["riders"][0]
    r2 = actors["riders"][1]
    off1 = RiderOffer(
        order_id=order_id,
        rider_id=r1["id"],
        status=OfferStatus.PENDING,
        expires_at=utcnow() + timedelta(seconds=30),
    )
    off2 = RiderOffer(
        order_id=order_id,
        rider_id=r2["id"],
        status=OfferStatus.PENDING,
        expires_at=utcnow() + timedelta(seconds=30),
    )
    db_session.add_all([off1, off2])
    await db_session.commit()

    resp1, resp2 = await asyncio.gather(
        client.post(
            f"/api/riders/{r1['id']}/offers/{off1.id}/accept",
            headers={"Authorization": f"Bearer {r1['token']}"},
        ),
        client.post(
            f"/api/riders/{r2['id']}/offers/{off2.id}/accept",
            headers={"Authorization": f"Bearer {r2['token']}"},
        ),
    )
    statuses = sorted([resp1.status_code, resp2.status_code])
    assert statuses == [200, 409]

    assignments = (await db_session.execute(select(Assignment).where(Assignment.order_id == order_id))).scalars().all()
    assert len(assignments) == 1


@pytest.mark.asyncio
async def test_rider_capacity_limit_and_multiple_orders(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 1, "restaurants": 1, "customers": 1, "rider_capacity": 1},
        )
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_item_id = rest_detail["menu_items"][0]["id"]
    rider = actors["riders"][0]

    # Put rider online near restaurant
    loc = await client.post(
        f"/api/riders/{rider['id']}/location",
        json={"lat": rest_detail["lat"], "lng": rest_detail["lng"]},
        headers={"Authorization": f"Bearer {rider['token']}"},
    )
    assert loc.status_code == 200

    o1 = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_item_id, "cap-o1"
    )
    o2 = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_item_id, "cap-o2"
    )

    off1 = RiderOffer(
        order_id=o1, rider_id=rider["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30)
    )
    off2 = RiderOffer(
        order_id=o2, rider_id=rider["id"], status=OfferStatus.PENDING, expires_at=utcnow() + timedelta(seconds=30)
    )
    db_session.add_all([off1, off2])
    await db_session.commit()

    r1, r2 = await asyncio.gather(
        client.post(f"/api/riders/{rider['id']}/offers/{off1.id}/accept", headers={"Authorization": f"Bearer {rider['token']}"}),
        client.post(f"/api/riders/{rider['id']}/offers/{off2.id}/accept", headers={"Authorization": f"Bearer {rider['token']}"}),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]

    rider_row = (await db_session.execute(select(Rider).where(Rider.id == rider["id"]))).scalar_one()
    assert rider_row.active_assignments_count == 1


@pytest.mark.asyncio
async def test_expired_offer_cannot_be_accepted(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 1, "customers": 1})
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_item_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    rider = actors["riders"][0]

    order_id = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_item_id, "exp-o1"
    )
    expired_offer = RiderOffer(
        order_id=order_id,
        rider_id=rider["id"],
        status=OfferStatus.PENDING,
        expires_at=utcnow() - timedelta(seconds=5),
    )
    db_session.add(expired_offer)
    await db_session.commit()

    resp = await client.post(
        f"/api/riders/{rider['id']}/offers/{expired_offer.id}/accept",
        headers={"Authorization": f"Bearer {rider['token']}"},
    )
    assert resp.status_code == 410
    assert resp.json()["error"]["code"] == "OFFER_EXPIRED"


@pytest.mark.asyncio
async def test_duplicate_queue_messages_offline_rider_and_cancelled_exclusion(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post("/api/eval/actors", json={"riders": 2, "restaurants": 1, "customers": 1})
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_item_id = rest_detail["menu_items"][0]["id"]

    r_offline = actors["riders"][0]
    r_online = actors["riders"][1]

    # Both send location, then mark r_offline as stale (>60s ago)
    await client.post(
        f"/api/riders/{r_offline['id']}/location",
        json={"lat": rest_detail["lat"], "lng": rest_detail["lng"]},
        headers={"Authorization": f"Bearer {r_offline['token']}"},
    )
    await fake_redis.hset(f"{RIDER_META_PREFIX}{r_offline['id']}", "last_seen_at", str(int(time.time()) - 120))

    await client.post(
        f"/api/riders/{r_online['id']}/location",
        json={"lat": rest_detail["lat"] + 0.001, "lng": rest_detail["lng"] + 0.001},
        headers={"Authorization": f"Bearer {r_online['token']}"},
    )

    order_id = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_item_id, "disp-o1"
    )

    # Outbox + duplicate dispatch calls
    published = await publish_pending_outbox_events(db_session, fake_redis)  # type: ignore[arg-type]
    assert published == 1

    off_a = await process_dispatch_for_order(db_session, fake_redis, order_id)  # type: ignore[arg-type]
    off_b = await process_dispatch_for_order(db_session, fake_redis, order_id)  # type: ignore[arg-type]
    assert off_a is not None and off_b is not None
    assert off_a.id == off_b.id
    assert off_a.rider_id == r_online["id"]  # Offline rider excluded!

    # Rider checks offers via GET /api/riders/:id/offers
    offers_resp = await client.get(
        f"/api/riders/{r_online['id']}/offers",
        headers={"Authorization": f"Bearer {r_online['token']}"},
    )
    assert offers_resp.status_code == 200
    assert len(offers_resp.json()["offers"]) == 1
    assert offers_resp.json()["offers"][0]["order_id"] == order_id

    # Cancel the order before acceptance -> offer can no longer be accepted
    cancel = await client.post(
        f"/api/orders/{order_id}/status",
        json={"status": "CANCELLED"},
        headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"},
    )
    assert cancel.status_code == 200

    accept_cancelled = await client.post(
        f"/api/riders/{r_online['id']}/offers/{off_a.id}/accept",
        headers={"Authorization": f"Bearer {r_online['token']}"},
    )
    assert accept_cancelled.status_code == 409


@pytest.mark.asyncio
async def test_worker_restart_recovery_and_offer_expiry_requeue(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post("/api/eval/actors", json={"riders": 2, "restaurants": 1, "customers": 1})
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_detail = (await client.get(f"/api/restaurants/{rest_id}")).json()
    menu_item_id = rest_detail["menu_items"][0]["id"]

    r1 = actors["riders"][0]
    r2 = actors["riders"][1]
    await client.post(
        f"/api/riders/{r1['id']}/location",
        json={"lat": rest_detail["lat"], "lng": rest_detail["lng"]},
        headers={"Authorization": f"Bearer {r1['token']}"},
    )
    await client.post(
        f"/api/riders/{r2['id']}/location",
        json={"lat": rest_detail["lat"] + 0.002, "lng": rest_detail["lng"] + 0.002},
        headers={"Authorization": f"Bearer {r2['token']}"},
    )

    order_id = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_item_id, "rec-o1"
    )

    # Simulate worker restart recovery directly from pending DispatchJob
    db_session.add(DispatchJob(order_id=order_id, status=DispatchJobStatus.PENDING, attempts=0))
    await db_session.commit()

    recovered = await recover_pending_dispatch_jobs(db_session, fake_redis)  # type: ignore[arg-type]
    assert recovered == 1

    first_offer = (
        await db_session.execute(select(RiderOffer).where(RiderOffer.order_id == order_id))
    ).scalar_one()
    assert first_offer.rider_id == r1["id"]

    # Force first offer expiry -> worker expires it and dispatches to r2
    first_offer.expires_at = utcnow() - timedelta(seconds=1)
    await db_session.commit()

    expired_count = await expire_stale_offers(db_session, fake_redis)  # type: ignore[arg-type]
    assert expired_count == 1

    all_offers = (
        await db_session.execute(select(RiderOffer).where(RiderOffer.order_id == order_id).order_by(RiderOffer.created_at))
    ).scalars().all()
    assert len(all_offers) == 2
    assert all_offers[0].status == OfferStatus.EXPIRED
    assert all_offers[1].rider_id == r2["id"]
    assert all_offers[1].status == OfferStatus.PENDING

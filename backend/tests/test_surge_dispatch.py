import time
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.base import utcnow
from app.models.dispatch import DispatchJob, DispatchJobStatus, RiderOffer
from app.models.order import Order
from app.models.restaurant import Restaurant
from app.services.dispatch_service import process_dispatch_for_order
from app.services.location_service import RIDER_META_PREFIX
from app.services.surge_service import (
    calculate_demand_score,
    get_surge_metrics,
    get_surge_state,
    prioritize_order_ids_by_surge,
)
from tests.fake_redis import FakeRedis


async def _create_ready_order(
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
    assert r.status_code == 201
    oid = r.json()["id"]
    await client.post("/api/payments/mock-pay", json={"order_id": oid}, headers={"Authorization": f"Bearer {cust_token}"})
    await client.post(f"/api/orders/{oid}/status", json={"status": "ACCEPTED"}, headers={"Authorization": f"Bearer {rest_token}"})
    await client.post(f"/api/orders/{oid}/status", json={"status": "READY"}, headers={"Authorization": f"Bearer {rest_token}"})
    return oid


@pytest.mark.asyncio
async def test_surge_radius_expansion_and_offline_exclusion(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    get_surge_state().invalidate_cache()
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 2, "restaurants": 1, "customers": 1, "near": {"lat": 28.61, "lng": 77.21}},
        )
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    rest_row = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest_id))).scalar_one()
    rest_row.lat = 28.6100
    rest_row.lng = 77.2100
    await db_session.commit()

    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    r_offline_near = actors["riders"][0]
    r_far_online = actors["riders"][1]

    # Put r_offline_near close, then mark offline (>60s ago)
    await client.post(
        f"/api/riders/{r_offline_near['id']}/location",
        json={"lat": 28.6105, "lng": 77.2105},
        headers={"Authorization": f"Bearer {r_offline_near['token']}"},
    )
    await fake_redis.hset(f"{RIDER_META_PREFIX}{r_offline_near['id']}", "last_seen_at", str(int(time.time()) - 120))

    # Put r_far_online ~8.5 km away (outside 5km base radius, inside 12km surge radius)
    await client.post(
        f"/api/riders/{r_far_online['id']}/location",
        json={"lat": 28.6860, "lng": 77.2100},
        headers={"Authorization": f"Bearer {r_far_online['token']}"},
    )

    oid = await _create_ready_order(
        client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, "surge-rad-1"
    )

    # With surge disabled: no rider within 5km -> returns None
    monkeypatch.setenv("ENABLE_SURGE_DISPATCH", "false")
    get_settings.cache_clear()
    off_disabled = await process_dispatch_for_order(db_session, fake_redis, oid)  # type: ignore[arg-type]
    assert off_disabled is None

    # With surge enabled: expands radius and assigns r_far_online (excluding offline near rider)
    monkeypatch.setenv("ENABLE_SURGE_DISPATCH", "true")
    get_settings.cache_clear()
    off_enabled = await process_dispatch_for_order(db_session, fake_redis, oid)  # type: ignore[arg-type]
    assert off_enabled is not None
    assert off_enabled.rider_id == r_far_online["id"]

    metrics = await get_surge_metrics(db_session)
    assert metrics["radius_expansions_count"] >= 1


@pytest.mark.asyncio
async def test_surge_prioritization_and_starvation_prevention(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    get_surge_state().invalidate_cache()
    actors = (
        await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 2, "customers": 1})
    ).json()
    rest_low_id = actors["restaurants"][0]["id"]
    rest_high_id = actors["restaurants"][1]["id"]

    # Place restaurants in two separate regional cells
    r_low = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest_low_id))).scalar_one()
    r_low.lat, r_low.lng = 28.500, 77.100
    r_high = (await db_session.execute(select(Restaurant).where(Restaurant.id == rest_high_id))).scalar_one()
    r_high.lat, r_high.lng = 28.700, 77.300
    await db_session.commit()

    m_low = (await client.get(f"/api/restaurants/{rest_low_id}")).json()["menu_items"][0]["id"]
    m_high = (await client.get(f"/api/restaurants/{rest_high_id}")).json()["menu_items"][0]["id"]

    # 1 order in low-demand region, 3 orders in high-demand region
    o_low = await _create_ready_order(client, actors["customers"][0]["token"], rest_low_id, actors["restaurants"][0]["token"], m_low, "low-1")
    o_high_1 = await _create_ready_order(client, actors["customers"][0]["token"], rest_high_id, actors["restaurants"][1]["token"], m_high, "high-1")
    o_high_2 = await _create_ready_order(client, actors["customers"][0]["token"], rest_high_id, actors["restaurants"][1]["token"], m_high, "high-2")
    o_high_3 = await _create_ready_order(client, actors["customers"][0]["token"], rest_high_id, actors["restaurants"][1]["token"], m_high, "high-3")

    # Initially high-demand region has higher score than fresh low-demand order
    get_surge_state().invalidate_cache()
    prioritized = await prioritize_order_ids_by_surge(db_session, [o_low, o_high_1, o_high_2, o_high_3])
    assert prioritized[-1] == o_low

    # Simulate o_low waiting 10 minutes -> starvation prevention boosts o_low to top priority!
    low_row = (await db_session.execute(select(Order).where(Order.id == o_low))).scalar_one()
    low_row.ready_at = utcnow() - timedelta(minutes=10)
    await db_session.commit()

    get_surge_state().invalidate_cache()
    prioritized_after_wait = await prioritize_order_ids_by_surge(db_session, [o_high_1, o_low])
    assert prioritized_after_wait[0] == o_low

    # Score sanity check
    ratio, score = calculate_demand_score(pending_in_region=4, available_riders=2, wait_seconds=120)
    assert ratio == 2.0
    assert score == 3.0


@pytest.mark.asyncio
async def test_surge_zero_riders_and_capacity_preserved(
    client: AsyncClient, db_session: AsyncSession, fake_redis: FakeRedis
) -> None:
    actors = (
        await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 1, "customers": 1, "rider_capacity": 1})
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]

    # Zero online riders -> job stays PENDING with retry backoff
    o1 = await _create_ready_order(client, actors["customers"][0]["token"], rest_id, actors["restaurants"][0]["token"], menu_id, "zero-r-1")
    off = await process_dispatch_for_order(db_session, fake_redis, o1)  # type: ignore[arg-type]
    assert off is None
    job = (await db_session.execute(select(DispatchJob).where(DispatchJob.order_id == o1))).scalar_one()
    assert job.status == DispatchJobStatus.PENDING
    assert job.last_error == "NO_ELIGIBLE_RIDER_AVAILABLE"

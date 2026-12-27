import asyncio

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.redis_client import set_redis_client
from tests.fake_redis import FakeRedis


@pytest.mark.asyncio
async def test_login_rate_limit_by_ip_and_retry_after(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_LOGIN_PER_MIN", "3")
    get_settings.cache_clear()

    await client.post(
        "/api/auth/register",
        json={"email": "rl_user@tomato.live", "password": "password123", "full_name": "RL User"},
    )

    # 3 requests below/at threshold succeed
    for _ in range(3):
        r = await client.post(
            "/api/auth/login",
            json={"email": "rl_user@tomato.live", "password": "password123"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert r.status_code == 200

    # 4th request from same IP -> 429 with Retry-After and standard error envelope
    blocked = await client.post(
        "/api/auth/login",
        json={"email": "rl_user@tomato.live", "password": "password123"},
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    # Independent IP is not blocked
    other_ip = await client.post(
        "/api/auth/login",
        json={"email": "rl_user@tomato.live", "password": "password123"},
        headers={"X-Forwarded-For": "203.0.113.11"},
    )
    assert other_ip.status_code == 200

    monkeypatch.delenv("RATE_LIMIT_LOGIN_PER_MIN", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_concurrent_rate_limiting_and_independent_actors(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_SUPPORT_ASK_PER_MIN", "3")
    get_settings.cache_clear()

    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 0, "restaurants": 1, "customers": 2},
        )
    ).json()
    rest_id = actors["restaurants"][0]["id"]
    menu_id = (await client.get(f"/api/restaurants/{rest_id}")).json()["menu_items"][0]["id"]
    c1 = actors["customers"][0]["token"]
    c2 = actors["customers"][1]["token"]

    o1 = (
        await client.post(
            "/api/orders",
            json={"restaurant_id": rest_id, "items": [{"menu_item_id": menu_id, "quantity": 1}]},
            headers={"Authorization": f"Bearer {c1}", "Idempotency-Key": "rl-o1"},
        )
    ).json()["id"]
    o2 = (
        await client.post(
            "/api/orders",
            json={"restaurant_id": rest_id, "items": [{"menu_item_id": menu_id, "quantity": 1}]},
            headers={"Authorization": f"Bearer {c2}", "Idempotency-Key": "rl-o2"},
        )
    ).json()["id"]

    # 6 concurrent AI support requests from customer 1 -> exactly 3 succeed, 3 return 429
    resps = await asyncio.gather(*[
        client.post(
            "/api/support/ask",
            json={"order_id": o1, "question": "Where is my order?"},
            headers={"Authorization": f"Bearer {c1}"},
        )
        for _ in range(6)
    ])
    assert sum(1 for r in resps if r.status_code == 200) == 3
    assert sum(1 for r in resps if r.status_code == 429) == 3

    # Customer 2 has an independent limit and still succeeds
    c2_resp = await client.post(
        "/api/support/ask",
        json={"order_id": o2, "question": "Where is my order?"},
        headers={"Authorization": f"Bearer {c2}"},
    )
    assert c2_resp.status_code == 200

    monkeypatch.delenv("RATE_LIMIT_SUPPORT_ASK_PER_MIN", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_rider_normal_5s_pings_eval_and_exempt_endpoints(client: AsyncClient) -> None:
    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 2, "restaurants": 1, "customers": 1},
        )
    ).json()
    rider = actors["riders"][0]

    # 12 location pings/min (every 5s) must never be blocked
    for _ in range(15):
        r = await client.post(
            f"/api/riders/{rider['id']}/location",
            json={"lat": 28.61, "lng": 77.21},
            headers={"Authorization": f"Bearer {rider['token']}"},
        )
        assert r.status_code == 200

    # Health & docs are never rate-limited
    for _ in range(15):
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/docs")).status_code == 200


@pytest.mark.asyncio
async def test_rate_limiter_disabled_and_redis_failure_fail_open(
    client: AsyncClient, fake_redis: FakeRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Disabled via feature flag
    monkeypatch.setenv("ENABLE_RATE_LIMITING", "false")
    monkeypatch.setenv("RATE_LIMIT_REGISTER_PER_MIN", "1")
    get_settings.cache_clear()

    for i in range(3):
        r = await client.post(
            "/api/auth/register",
            json={"email": f"flag_off_{i}@tomato.live", "password": "password123", "full_name": "Flag Off"},
        )
        assert r.status_code == 201

    # 2. Enabled, but Redis raises an exception -> fails open gracefully
    monkeypatch.setenv("ENABLE_RATE_LIMITING", "true")
    get_settings.cache_clear()

    class BrokenRedis:
        async def eval(self, *args, **kwargs):
            raise ConnectionError("Redis unreachable")

    set_redis_client(BrokenRedis())  # type: ignore[arg-type]
    r_ok = await client.post(
        "/api/auth/register",
        json={"email": "fail_open_1@tomato.live", "password": "password123", "full_name": "Fail Open 1"},
    )
    assert r_ok.status_code == 201

    set_redis_client(fake_redis)  # type: ignore[arg-type]
    monkeypatch.delenv("RATE_LIMIT_REGISTER_PER_MIN", raising=False)
    get_settings.cache_clear()

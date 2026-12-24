import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_admin_overview_dispatch_analytics_and_live_map(client: AsyncClient) -> None:
    admin_reg = await client.post(
        "/api/auth/register",
        json={
            "email": "admin_ops@tomato.live",
            "password": "password123",
            "full_name": "Ops Admin",
            "role": "ADMIN",
        },
    )
    assert admin_reg.status_code == 201
    admin_token = admin_reg.json()["access_token"]

    actors = (
        await client.post(
            "/api/eval/actors",
            json={"riders": 2, "restaurants": 1, "customers": 1},
        )
    ).json()

    rider = actors["riders"][0]
    await client.post(
        f"/api/riders/{rider['id']}/location",
        json={"lat": 28.6139, "lng": 77.209},
        headers={"Authorization": f"Bearer {rider['token']}"},
    )

    # Non-admin blocked
    cust_forbidden = await client.get(
        "/api/admin/overview",
        headers={"Authorization": f"Bearer {actors['customers'][0]['token']}"},
    )
    assert cust_forbidden.status_code == 403

    overview = await client.get("/api/admin/overview", headers={"Authorization": f"Bearer {admin_token}"})
    assert overview.status_code == 200
    assert overview.json()["online_riders"] == 1
    assert overview.json()["offline_riders"] == 1

    dispatch = await client.get("/api/admin/dispatch", headers={"Authorization": f"Bearer {admin_token}"})
    assert dispatch.status_code == 200
    assert "avg_dispatch_latency_seconds" in dispatch.json()

    analytics = await client.get("/api/admin/analytics", headers={"Authorization": f"Bearer {admin_token}"})
    assert analytics.status_code == 200
    assert "payment_success_rate" in analytics.json()

    live_map = await client.get("/api/admin/live-map", headers={"Authorization": f"Bearer {admin_token}"})
    assert live_map.status_code == 200
    assert len(live_map.json()["riders"]) == 2
    assert len(live_map.json()["restaurants"]) == 1

    sim_status = await client.get("/api/admin/simulation/status", headers={"Authorization": f"Bearer {admin_token}"})
    assert sim_status.status_code == 200
    assert sim_status.json()["running"] is False

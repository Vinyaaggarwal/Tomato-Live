import pytest
from httpx import AsyncClient

from app.core.config import get_settings


@pytest.mark.asyncio
async def test_health_and_docs(client: AsyncClient) -> None:
    root_resp = await client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json() == {
        "service": "Tomato Live API",
        "status": "online",
        "description": "Real-time food delivery and intelligent rider dispatch backend",
        "frontend": "https://tomato-live-olive.vercel.app",
        "documentation": "https://tomato-live-4ba6.onrender.com/docs",
        "health": "https://tomato-live-4ba6.onrender.com/health",
        "github": "https://github.com/Vinyaaggarwal/Tomato-Live",
    }

    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    docs_resp = await client.get("/docs")
    assert docs_resp.status_code == 200


@pytest.mark.asyncio
async def test_register_login_and_me_for_all_roles(client: AsyncClient) -> None:
    roles = [
        ("customer@tomato.live", "CUSTOMER", "customer_id"),
        ("restaurant@tomato.live", "RESTAURANT", "restaurant_id"),
        ("rider@tomato.live", "RIDER", "rider_id"),
        ("admin@tomato.live", "ADMIN", None),
    ]
    for email, role, profile_field in roles:
        reg = await client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "password123",
                "full_name": f"Test {role}",
                "role": role,
            },
        )
        assert reg.status_code == 201, reg.text
        data = reg.json()
        assert data["access_token"]
        assert data["user"]["role"] == role
        if profile_field:
            assert data["user"][profile_field] is not None

        login = await client.post(
            "/api/auth/login",
            json={"email": email, "password": "password123"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]

        me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["email"] == email


@pytest.mark.asyncio
async def test_duplicate_email_and_invalid_login_error_envelope(client: AsyncClient) -> None:
    await client.post(
        "/api/auth/register",
        json={"email": "dup@tomato.live", "password": "password123", "full_name": "Dup User"},
    )
    dup = await client.post(
        "/api/auth/register",
        json={"email": "dup@tomato.live", "password": "password123", "full_name": "Dup User"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    bad_login = await client.post(
        "/api/auth/login",
        json={"email": "dup@tomato.live", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_rbac_menu_management(client: AsyncClient) -> None:
    cust = await client.post(
        "/api/auth/register",
        json={"email": "c1@tomato.live", "password": "password123", "full_name": "Cust", "role": "CUSTOMER"},
    )
    cust_token = cust.json()["access_token"]

    rest1 = await client.post(
        "/api/auth/register",
        json={
            "email": "r1@tomato.live",
            "password": "password123",
            "full_name": "Rest 1",
            "role": "RESTAURANT",
            "restaurant_name": "Spice Garden",
        },
    )
    rest1_token = rest1.json()["access_token"]

    rest2 = await client.post(
        "/api/auth/register",
        json={
            "email": "r2@tomato.live",
            "password": "password123",
            "full_name": "Rest 2",
            "role": "RESTAURANT",
            "restaurant_name": "Pizza Hub",
        },
    )
    rest2_token = rest2.json()["access_token"]

    # Customer cannot create menu item
    forbidden = await client.post(
        "/api/restaurants/menu",
        json={"name": "Pasta", "price_cents": 19900},
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"

    # Restaurant 1 creates a menu item
    created = await client.post(
        "/api/restaurants/menu",
        json={"name": "Butter Chicken", "price_cents": 35000},
        headers={"Authorization": f"Bearer {rest1_token}"},
    )
    assert created.status_code == 201
    item_id = created.json()["id"]

    # Restaurant 2 cannot update Restaurant 1's menu item
    cross_edit = await client.patch(
        f"/api/restaurants/menu/{item_id}",
        json={"price_cents": 100},
        headers={"Authorization": f"Bearer {rest2_token}"},
    )
    assert cross_edit.status_code == 403
    assert cross_edit.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_eval_actors_endpoint(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    resp = await client.post(
        "/api/eval/actors",
        json={
            "riders": 3,
            "restaurants": 2,
            "customers": 4,
            "near": {"lat": 28.61, "lng": 77.21},
            "rider_capacity": 2,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(body["riders"]) == 3
    assert len(body["restaurants"]) == 2
    assert len(body["customers"]) == 4
    assert body["riders"][0]["capacity"] == 2

    # Verify returned rider token works with /api/auth/me
    rider_me = await client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {body['riders'][0]['token']}"},
    )
    assert rider_me.status_code == 200
    assert rider_me.json()["role"] == "RIDER"

    # Verify disabled when EVAL_MODE=false
    monkeypatch.setenv("EVAL_MODE", "false")
    get_settings.cache_clear()
    disabled = await client.post("/api/eval/actors", json={"riders": 1, "restaurants": 1, "customers": 1})
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "EVAL_MODE_DISABLED"
    monkeypatch.setenv("EVAL_MODE", "true")
    get_settings.cache_clear()

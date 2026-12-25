import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.security import hash_password, verify_password


@pytest.mark.asyncio
async def test_admin_registration_and_mock_pay_blocked_in_production(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EVAL_MODE", "false")
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()

    admin_resp = await client.post(
        "/api/auth/register",
        json={
            "email": "attacker@tomato.live",
            "password": "password123",
            "full_name": "Attacker",
            "role": "ADMIN",
        },
    )
    assert admin_resp.status_code == 403
    assert admin_resp.json()["error"]["code"] == "ADMIN_REGISTRATION_DISABLED"

    cust_resp = await client.post(
        "/api/auth/register",
        json={
            "email": "prod_cust@tomato.live",
            "password": "password123",
            "full_name": "Prod Customer",
            "role": "CUSTOMER",
        },
    )
    assert cust_resp.status_code == 201
    token = cust_resp.json()["access_token"]

    mock_resp = await client.post(
        "/api/payments/mock-pay",
        json={"order_id": "nonexistent"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert mock_resp.status_code == 403
    assert mock_resp.json()["error"]["code"] == "MOCK_PAYMENT_DISABLED"

    monkeypatch.setenv("EVAL_MODE", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()


def test_direct_bcrypt_hash_and_verify() -> None:
    pw_hash = hash_password("SecurePass!123")
    assert pw_hash.startswith("$2b$")
    assert verify_password("SecurePass!123", pw_hash) is True
    assert verify_password("WrongPass", pw_hash) is False

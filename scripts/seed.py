"""Seed demo accounts and sample menu items for Tomato Live."""

import os
import sys
import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

DEMO_USERS = [
    {
        "email": "customer@tomato.live",
        "password": "demo1234",
        "full_name": "Aarav Sharma",
        "role": "CUSTOMER",
        "lat": 28.622,
        "lng": 77.218,
    },
    {
        "email": "restaurant@tomato.live",
        "password": "demo1234",
        "full_name": "Chef Vikram",
        "role": "RESTAURANT",
        "restaurant_name": "Tomato Bistro Delhi",
        "restaurant_address": "Connaught Place, New Delhi",
        "lat": 28.6139,
        "lng": 77.2090,
    },
    {
        "email": "rider@tomato.live",
        "password": "demo1234",
        "full_name": "Rohan Verma",
        "role": "RIDER",
        "vehicle_type": "bike",
        "capacity": 2,
    },
    {
        "email": "admin@tomato.live",
        "password": "demo1234",
        "full_name": "Ops Commander",
        "role": "ADMIN",
    },
]

EXTRA_MENU_ITEMS = [
    {"name": "Butter Chicken Bowl", "category": "Mains", "price_cents": 32000, "description": "Slow-cooked makhani gravy with jeera rice"},
    {"name": "Paneer Tikka Wrap", "category": "Wraps", "price_cents": 22000, "description": "Char-grilled cottage cheese in roomali roti"},
    {"name": "Crispy Masala Fries", "category": "Sides", "price_cents": 14000, "description": "Spiced potato fries with mint dip"},
]


def main() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
        rest_token = None
        for u in DEMO_USERS:
            resp = client.post("/api/auth/register", json=u)
            if resp.status_code == 201:
                print(f"Created {u['role']}: {u['email']}")
                if u["role"] == "RESTAURANT":
                    rest_token = resp.json()["access_token"]
            elif resp.status_code == 409:
                print(f"Already exists {u['role']}: {u['email']}")
                if u["role"] == "RESTAURANT":
                    login = client.post("/api/auth/login", json={"email": u["email"], "password": u["password"]})
                    rest_token = login.json()["access_token"]
            else:
                print(f"Failed {u['email']}: {resp.text}", file=sys.stderr)

        if rest_token:
            for item in EXTRA_MENU_ITEMS:
                client.post(
                    "/api/restaurants/menu",
                    json=item,
                    headers={"Authorization": f"Bearer {rest_token}"},
                )
            print("Seeded sample menu items.")


if __name__ == "__main__":
    main()

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class SimulationState:
    running: bool = False
    stop_requested: bool = False
    total_orders: int = 0
    orders_assigned: int = 0
    orders_pending: int = 0
    orders_delivered: int = 0
    duplicate_assignments: int = 0
    capacity_violations: int = 0
    avg_dispatch_latency_ms: float = 0.0
    error: str | None = None
    _task: asyncio.Task[None] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "total_orders": self.total_orders,
            "orders_assigned": self.orders_assigned,
            "orders_pending": self.orders_pending,
            "orders_delivered": self.orders_delivered,
            "duplicate_assignments": self.duplicate_assignments,
            "capacity_violations": self.capacity_violations,
            "avg_dispatch_latency_ms": self.avg_dispatch_latency_ms,
            "error": self.error,
        }


_sim_state = SimulationState()


def get_simulation_status() -> dict[str, Any]:
    return _sim_state.to_dict()


async def _run_simulation(
    base_url: str,
    riders_count: int,
    restaurants_count: int,
    customers_count: int,
    orders_count: int,
) -> None:
    global _sim_state
    _sim_state.running = True
    _sim_state.stop_requested = False
    _sim_state.error = None
    _sim_state.total_orders = orders_count
    _sim_state.orders_assigned = 0
    _sim_state.orders_pending = orders_count
    _sim_state.orders_delivered = 0
    _sim_state.duplicate_assignments = 0
    _sim_state.capacity_violations = 0
    _sim_state.avg_dispatch_latency_ms = 0.0

    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=20.0) as client:
            actors_resp = await client.post(
                "/api/eval/actors",
                json={
                    "riders": riders_count,
                    "restaurants": restaurants_count,
                    "customers": customers_count,
                    "near": {"lat": 28.6139, "lng": 77.2090},
                    "rider_capacity": 2,
                },
            )
            actors_resp.raise_for_status()
            actors = actors_resp.json()
            riders = actors["riders"]
            restaurants = actors["restaurants"]
            customers = actors["customers"]

            # Fetch menu items
            rest_menus: dict[str, tuple[str, str]] = {}
            for r in restaurants:
                detail = (await client.get(f"/api/restaurants/{r['id']}")).json()
                rest_menus[r["id"]] = (r["token"], detail["menu_items"][0]["id"])

            # Send initial rider locations
            for r in riders:
                await client.post(
                    f"/api/riders/{r['id']}/location",
                    json={
                        "lat": 28.6139 + random.uniform(-0.015, 0.015),
                        "lng": 77.2090 + random.uniform(-0.015, 0.015),
                    },
                    headers={"Authorization": f"Bearer {r['token']}"},
                )

            # Create, pay, accept, and mark READY
            ready_times: dict[str, float] = {}
            for idx in range(orders_count):
                if _sim_state.stop_requested:
                    break
                cust = random.choice(customers)
                rest = random.choice(restaurants)
                rest_token, menu_id = rest_menus[rest["id"]]

                o_resp = await client.post(
                    "/api/orders",
                    json={
                        "restaurant_id": rest["id"],
                        "items": [{"menu_item_id": menu_id, "quantity": 1}],
                        "delivery_lat": 28.6139 + random.uniform(-0.02, 0.02),
                        "delivery_lng": 77.2090 + random.uniform(-0.02, 0.02),
                    },
                    headers={
                        "Authorization": f"Bearer {cust['token']}",
                        "Idempotency-Key": f"sim-{int(time.time())}-{idx}",
                    },
                )
                if o_resp.status_code not in (200, 201):
                    continue
                oid = o_resp.json()["id"]
                await client.post(
                    "/api/payments/mock-pay",
                    json={"order_id": oid},
                    headers={"Authorization": f"Bearer {cust['token']}"},
                )
                await client.post(
                    f"/api/orders/{oid}/status",
                    json={"status": "ACCEPTED"},
                    headers={"Authorization": f"Bearer {rest_token}"},
                )
                await client.post(
                    f"/api/orders/{oid}/status",
                    json={"status": "READY"},
                    headers={"Authorization": f"Bearer {rest_token}"},
                )
                ready_times[oid] = time.perf_counter()

            # Poll offers and fulfill deliveries
            latencies_ms: list[float] = []
            assigned_orders: set[str] = set()
            delivered_orders: set[str] = set()

            for _ in range(25):
                if _sim_state.stop_requested or len(delivered_orders) >= len(ready_times):
                    break
                # Refresh rider locations
                for r in riders:
                    await client.post(
                        f"/api/riders/{r['id']}/location",
                        json={
                            "lat": 28.6139 + random.uniform(-0.015, 0.015),
                            "lng": 77.2090 + random.uniform(-0.015, 0.015),
                        },
                        headers={"Authorization": f"Bearer {r['token']}"},
                    )
                    offers_res = await client.get(
                        f"/api/riders/{r['id']}/offers",
                        headers={"Authorization": f"Bearer {r['token']}"},
                    )
                    for off in offers_res.json().get("offers", []):
                        acc = await client.post(
                            f"/api/riders/{r['id']}/offers/{off['offer_id']}/accept",
                            headers={"Authorization": f"Bearer {r['token']}"},
                        )
                        if acc.status_code == 200:
                            oid = off["order_id"]
                            if oid in assigned_orders:
                                _sim_state.duplicate_assignments += 1
                            assigned_orders.add(oid)
                            if oid in ready_times:
                                latencies_ms.append((time.perf_counter() - ready_times[oid]) * 1000.0)
                            await client.post(
                                f"/api/orders/{oid}/status",
                                json={"status": "PICKED_UP"},
                                headers={"Authorization": f"Bearer {r['token']}"},
                            )
                            await client.post(
                                f"/api/orders/{oid}/status",
                                json={"status": "DELIVERED"},
                                headers={"Authorization": f"Bearer {r['token']}"},
                            )
                            delivered_orders.add(oid)

                _sim_state.orders_assigned = len(assigned_orders)
                _sim_state.orders_delivered = len(delivered_orders)
                _sim_state.orders_pending = max(0, len(ready_times) - len(assigned_orders))
                if latencies_ms:
                    _sim_state.avg_dispatch_latency_ms = round(sum(latencies_ms) / len(latencies_ms), 1)
                await asyncio.sleep(1.0)
    except Exception as exc:
        logger.exception("Simulation error")
        _sim_state.error = str(exc)
    finally:
        _sim_state.running = False


def start_simulation(
    base_url: str,
    riders: int,
    restaurants: int,
    customers: int,
    orders: int,
) -> dict[str, Any]:
    if _sim_state.running:
        return _sim_state.to_dict()
    _sim_state._task = asyncio.create_task(
        _run_simulation(base_url, riders, restaurants, customers, orders)
    )
    return _sim_state.to_dict()


def stop_simulation() -> dict[str, Any]:
    _sim_state.stop_requested = True
    return _sim_state.to_dict()

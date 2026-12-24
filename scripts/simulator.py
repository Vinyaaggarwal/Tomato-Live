"""Tomato Live — Concurrent Load & Dispatch Simulator (HTTP API only)."""

import argparse
import asyncio
import hashlib
import hmac
import json
import random
import statistics
import time

import httpx


def sign_webhook(secret: str, raw_body: bytes) -> str:
    ts = int(time.time())
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.".encode("utf-8") + raw_body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


async def run_simulation(args: argparse.Namespace) -> None:
    async with httpx.AsyncClient(base_url=args.base_url, timeout=30.0) as client:
        print(f"[1/4] Creating {args.riders} riders, {args.restaurants} restaurants, {args.customers} customers...")
        actors_resp = await client.post(
            "/api/eval/actors",
            json={
                "riders": args.riders,
                "restaurants": args.restaurants,
                "customers": args.customers,
                "near": {"lat": 28.6139, "lng": 77.2090},
                "rider_capacity": args.capacity,
            },
        )
        actors_resp.raise_for_status()
        actors = actors_resp.json()
        riders = actors["riders"]
        restaurants = actors["restaurants"]
        customers = actors["customers"]

        rest_menus: dict[str, tuple[str, str]] = {}
        for r in restaurants:
            detail = (await client.get(f"/api/restaurants/{r['id']}")).json()
            rest_menus[r["id"]] = (r["token"], detail["menu_items"][0]["id"])

        offline_cutoff = int(len(riders) * args.offline_pct)
        online_riders = riders[offline_cutoff:]

        stop_pings = asyncio.Event()

        async def ping_loop() -> None:
            while not stop_pings.is_set():
                await asyncio.gather(
                    *[
                        client.post(
                            f"/api/riders/{r['id']}/location",
                            json={
                                "lat": 28.6139 + random.uniform(-0.015, 0.015),
                                "lng": 77.2090 + random.uniform(-0.015, 0.015),
                            },
                            headers={"Authorization": f"Bearer {r['token']}"},
                        )
                        for r in online_riders
                    ],
                    return_exceptions=True,
                )
                await asyncio.sleep(5.0)

        ping_task = asyncio.create_task(ping_loop())
        await asyncio.sleep(0.5)

        print(f"[2/4] Concurrently creating, paying, and readying {args.orders} orders...")
        ready_times: dict[str, float] = {}
        sem = asyncio.Semaphore(25)

        async def create_and_ready(idx: int) -> None:
            async with sem:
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
                        "Idempotency-Key": f"cli-sim-{int(time.time())}-{idx}",
                    },
                )
                if o_resp.status_code not in (200, 201):
                    return
                order = o_resp.json()
                oid = order["id"]
                if args.webhook_secret:
                    body = json.dumps({
                        "id": f"evt_sim_{oid}",
                        "type": "payment.succeeded",
                        "data": {"order_id": oid, "amount": order["total"]},
                    }).encode("utf-8")
                    await client.post(
                        "/api/payments/webhook",
                        content=body,
                        headers={"X-Signature": sign_webhook(args.webhook_secret, body), "Content-Type": "application/json"},
                    )
                else:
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

        await asyncio.gather(*[create_and_ready(i) for i in range(args.orders)])

        print(f"[3/4] Polling rider offers and fulfilling {len(ready_times)} orders...")
        assigned_orders: set[str] = set()
        delivered_orders: set[str] = set()
        duplicate_assignments = 0
        capacity_violations = 0
        rider_active_counts: dict[str, int] = {r["id"]: 0 for r in riders}
        latencies_ms: list[float] = []

        deadline = time.perf_counter() + args.timeout_seconds
        while time.perf_counter() < deadline and len(delivered_orders) < len(ready_times):
            for r in online_riders:
                offers_resp = await client.get(
                    f"/api/riders/{r['id']}/offers",
                    headers={"Authorization": f"Bearer {r['token']}"},
                )
                for off in offers_resp.json().get("offers", []):
                    if random.random() < args.expire_pct:
                        continue
                    acc = await client.post(
                        f"/api/riders/{r['id']}/offers/{off['offer_id']}/accept",
                        headers={"Authorization": f"Bearer {r['token']}"},
                    )
                    if acc.status_code == 200:
                        oid = off["order_id"]
                        if oid in assigned_orders:
                            duplicate_assignments += 1
                        assigned_orders.add(oid)
                        rider_active_counts[r["id"]] += 1
                        if rider_active_counts[r["id"]] > r["capacity"]:
                            capacity_violations += 1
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
                        rider_active_counts[r["id"]] -= 1
                        delivered_orders.add(oid)
            await asyncio.sleep(1.0)

        stop_pings.set()
        ping_task.cancel()

        avg_lat = round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0
        p95_lat = round(sorted(latencies_ms)[int(0.95 * len(latencies_ms))], 2) if latencies_ms else 0.0

        print("\n[4/4] === SIMULATION REPORT ===")
        print(f"Total orders:               {len(ready_times)}")
        print(f"Successfully assigned:      {len(assigned_orders)}")
        print(f"Unassigned orders:          {len(ready_times) - len(assigned_orders)}")
        print(f"Duplicate assignments:      {duplicate_assignments}")
        print(f"Capacity violations:        {capacity_violations}")
        print(f"Average dispatch latency:   {avg_lat} ms")
        print(f"P95 dispatch latency:       {p95_lat} ms")
        print(f"Successful deliveries:      {len(delivered_orders)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tomato Live Dispatch Simulator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--restaurants", type=int, default=10)
    parser.add_argument("--customers", type=int, default=300)
    parser.add_argument("--orders", type=int, default=200)
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--offline-pct", type=float, default=0.1)
    parser.add_argument("--expire-pct", type=float, default=0.05)
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--webhook-secret", default="whsec_aiopen_r2_test")
    args = parser.parse_args()
    asyncio.run(run_simulation(args))


if __name__ == "__main__":
    main()

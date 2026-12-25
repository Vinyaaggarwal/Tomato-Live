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
    total_requests = 0
    failed_requests = 0
    successful_payments = 0

    async def tracked_request(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> httpx.Response:
        nonlocal total_requests, failed_requests
        total_requests += 1
        resp = await client.request(method, url, **kwargs)
        if resp.status_code >= 500:
            failed_requests += 1
        return resp

    async with httpx.AsyncClient(base_url=args.base_url, timeout=30.0) as client:
        print(f"[1/4] Creating {args.riders} riders, {args.restaurants} restaurants, {args.customers} customers...")
        actors_resp = await tracked_request(
            client,
            "POST",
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
            detail = (await tracked_request(client, "GET", f"/api/restaurants/{r['id']}")).json()
            rest_menus[r["id"]] = (r["token"], detail["menu_items"][0]["id"])

        offline_cutoff = int(len(riders) * args.offline_pct)
        online_riders = riders[offline_cutoff:]

        stop_pings = asyncio.Event()

        async def ping_loop() -> None:
            while not stop_pings.is_set():
                await asyncio.gather(
                    *[
                        tracked_request(
                            client,
                            "POST",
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

        print(
            f"[2/4] Concurrently creating, paying, and readying {args.orders} orders "
            f"(generation window: {args.duration_seconds}s)..."
        )
        ready_times: dict[str, float] = {}
        offer_seen_times: dict[str, float] = {}
        offer_latencies_ms: list[float] = []
        sem = asyncio.Semaphore(10)
        poll_sem = asyncio.Semaphore(25)
        interval = args.duration_seconds / max(args.orders, 1)

        async def create_and_ready(idx: int) -> None:
            nonlocal successful_payments
            if interval > 0:
                await asyncio.sleep(idx * interval)
            async with sem:
                cust = random.choice(customers)
                rest = random.choice(restaurants)
                rest_token, menu_id = rest_menus[rest["id"]]
                o_resp = await tracked_request(
                    client,
                    "POST",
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
                    pay_r = await tracked_request(
                        client,
                        "POST",
                        "/api/payments/webhook",
                        content=body,
                        headers={"X-Signature": sign_webhook(args.webhook_secret, body), "Content-Type": "application/json"},
                    )
                else:
                    pay_r = await tracked_request(
                        client,
                        "POST",
                        "/api/payments/mock-pay",
                        json={"order_id": oid},
                        headers={"Authorization": f"Bearer {cust['token']}"},
                    )
                if pay_r.status_code == 200:
                    successful_payments += 1
                await tracked_request(
                    client,
                    "POST",
                    f"/api/orders/{oid}/status",
                    json={"status": "ACCEPTED"},
                    headers={"Authorization": f"Bearer {rest_token}"},
                )
                await tracked_request(
                    client,
                    "POST",
                    f"/api/orders/{oid}/status",
                    json={"status": "READY"},
                    headers={"Authorization": f"Bearer {rest_token}"},
                )
                ready_times[oid] = time.perf_counter()

        # Run order generation and rider fulfillment concurrently when duration > 0
        assigned_orders: set[str] = set()
        delivered_orders: set[str] = set()
        duplicate_assignments = 0
        capacity_violations = 0
        rider_active_counts: dict[str, int] = {r["id"]: 0 for r in riders}
        latencies_ms: list[float] = []
        gen_done = asyncio.Event()

        async def generate_all() -> None:
            await asyncio.gather(*[create_and_ready(i) for i in range(args.orders)])
            gen_done.set()

        async def poll_and_fulfill_rider(r: dict) -> None:
            nonlocal duplicate_assignments, capacity_violations
            async with poll_sem:
                offers_resp = await tracked_request(
                    client,
                    "GET",
                    f"/api/riders/{r['id']}/offers",
                    headers={"Authorization": f"Bearer {r['token']}"},
                )
                for off in offers_resp.json().get("offers", []):
                    oid = off["order_id"]
                    if oid not in offer_seen_times and oid in ready_times:
                        offer_seen_times[oid] = time.perf_counter()
                        offer_latencies_ms.append((offer_seen_times[oid] - ready_times[oid]) * 1000.0)
                    if random.random() < args.expire_pct:
                        continue
                    acc = await tracked_request(
                        client,
                        "POST",
                        f"/api/riders/{r['id']}/offers/{off['offer_id']}/accept",
                        headers={"Authorization": f"Bearer {r['token']}"},
                    )
                    if acc.status_code == 200:
                        if oid in assigned_orders:
                            duplicate_assignments += 1
                        assigned_orders.add(oid)
                        rider_active_counts[r["id"]] += 1
                        if rider_active_counts[r["id"]] > r["capacity"]:
                            capacity_violations += 1
                        if oid in ready_times:
                            latencies_ms.append((time.perf_counter() - ready_times[oid]) * 1000.0)
                        await tracked_request(
                            client,
                            "POST",
                            f"/api/orders/{oid}/status",
                            json={"status": "PICKED_UP"},
                            headers={"Authorization": f"Bearer {r['token']}"},
                        )
                        await tracked_request(
                            client,
                            "POST",
                            f"/api/orders/{oid}/status",
                            json={"status": "DELIVERED"},
                            headers={"Authorization": f"Bearer {r['token']}"},
                        )
                        rider_active_counts[r["id"]] -= 1
                        delivered_orders.add(oid)

        async def fulfill_all() -> None:
            deadline = time.perf_counter() + args.duration_seconds + args.timeout_seconds
            while time.perf_counter() < deadline:
                if gen_done.is_set() and len(delivered_orders) >= len(ready_times):
                    break
                await asyncio.gather(*[poll_and_fulfill_rider(r) for r in online_riders], return_exceptions=True)
                await asyncio.sleep(1.5)

        await asyncio.gather(generate_all(), fulfill_all())

        stop_pings.set()
        ping_task.cancel()

        avg_lat = round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0
        p95_lat = round(sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))], 2) if latencies_ms else 0.0
        max_lat = round(max(latencies_ms), 2) if latencies_ms else 0.0
        avg_off = round(statistics.mean(offer_latencies_ms), 2) if offer_latencies_ms else 0.0
        p95_off = round(sorted(offer_latencies_ms)[int(0.95 * (len(offer_latencies_ms) - 1))], 2) if offer_latencies_ms else 0.0
        err_rate = round((failed_requests / max(total_requests, 1)) * 100.0, 3)

        print("\n[4/4] === SIMULATION REPORT ===")
        print(f"Total orders created:       {len(ready_times)}")
        print(f"Successful payments:        {successful_payments}")
        print(f"Orders assigned:            {len(assigned_orders)}")
        print(f"Orders pending:             {len(ready_times) - len(assigned_orders)}")
        print(f"Orders delivered:           {len(delivered_orders)}")
        print(f"Duplicate assignments:      {duplicate_assignments}")
        print(f"Capacity violations:        {capacity_violations}")
        print(f"Avg READY->offer latency:   {avg_off} ms (P95: {p95_off} ms)")
        print(f"Avg READY->accept latency:  {avg_lat} ms")
        print(f"P95 READY->accept latency:  {p95_lat} ms")
        print(f"Max READY->accept latency:  {max_lat} ms")
        print(f"API error rate (5xx):       {err_rate}% ({failed_requests}/{total_requests})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tomato Live Dispatch Simulator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--restaurants", type=int, default=10)
    parser.add_argument("--customers", type=int, default=300)
    parser.add_argument("--orders", type=int, default=300)
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--duration-seconds", type=float, default=0.0)
    parser.add_argument("--offline-pct", type=float, default=0.1)
    parser.add_argument("--expire-pct", type=float, default=0.05)
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--webhook-secret", default="whsec_aiopen_r2_test")
    args = parser.parse_args()
    asyncio.run(run_simulation(args))


if __name__ == "__main__":
    main()

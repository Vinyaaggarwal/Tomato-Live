# Tomato Live — Architecture & Engineering Walkthrough

This document explains the core reliability, concurrency, geospatial, real-time streaming, and AI grounding mechanisms in **Tomato Live**, with exact references to the source files and functions.

## Actual Deployed Cloud Architecture

- **Frontend:** Vercel React + TypeScript + Vite SPA (`https://tomato-live-olive.vercel.app`) with SPA rewrites (`frontend/vercel.json`).
- **Backend + Embedded Async Worker:** Single Render Free Docker web service (`https://tomato-live-4ba6.onrender.com`, `backend/Dockerfile` → `backend/start.sh` running `alembic upgrade head && exec uvicorn app.main:app`). `RUN_EMBEDDED_WORKER=true` starts `_embedded_worker_loop` (`backend/app/main.py`) with `WORKER_POLL_INTERVAL_SECONDS=5.0` and exponential failure backoff.
- **Database:** Neon PostgreSQL (`DATABASE_URL` with `?ssl=require` for `asyncpg`, `SYNC_DATABASE_URL` with `?sslmode=require` for Alembic/`psycopg`).
- **Redis:** Upstash Redis over TLS (`rediss://`) for GEO, Streams, TTL hashes, and SSE Pub/Sub.
- **AI Support:** Groq OpenAI-compatible API (`openai/gpt-oss-120b`) with tool calling and deterministic fallback.

*(For local Docker Compose, the dispatch worker runs as an independent `worker` container with `RUN_EMBEDDED_WORKER=false`.)*

---

## 1. How Duplicate Assignments Are Prevented
- **Database Constraint:** `Assignment.order_id` has `unique=True` in `backend/app/models/dispatch.py` (`assignments` table), making it physically impossible for PostgreSQL to store two assignments for the same order.
- **Row-Level Locking & Consistent Lock Ordering:** In `backend/app/services/dispatch_service.py` (`accept_offer`), rows are locked in the deterministic order `Order -> Rider -> RiderOffer` using `.with_for_update()`.
- **Atomic Conditional Update:** `accept_offer` executes:
  ```python
  update(Order).where(
      Order.id == order.id,
      Order.status == OrderStatus.READY,
      Order.assigned_rider_id.is_(None),
  ).values(assigned_rider_id=rider.id)
  ```
  If `rowcount == 0`, the transaction rolls back and returns `409 ORDER_ALREADY_ASSIGNED`. Any competing pending offers for the same order are marked `CANCELLED`.
- **Duplicate Queue Message Idempotency:** `process_dispatch_for_order` in `backend/app/services/dispatch_service.py` checks for an existing unexpired `PENDING` `RiderOffer` on `order_id` before creating a new offer.

---

## 2. How Rider Capacity Is Enforced
- **Database Check Constraints:** `Rider` in `backend/app/models/rider.py` enforces `capacity >= 1`, `active_assignments_count >= 0`, and `active_assignments_count <= capacity`.
- **Atomic Increment:** `accept_offer` (`backend/app/services/dispatch_service.py`) executes:
  ```python
  update(Rider).where(
      Rider.id == rider.id,
      Rider.active_assignments_count < Rider.capacity,
  ).values(active_assignments_count=Rider.active_assignments_count + 1)
  ```
  If `rowcount == 0`, it rolls back and returns `409 RIDER_CAPACITY_EXCEEDED`.
- **Capacity Release:** `transition_order_status` in `backend/app/services/order_service.py` decrements `Rider.active_assignments_count` when an assigned order transitions to `DELIVERED` or `CANCELLED`, and syncs `active_assignments_count` to Redis `rider:meta:<rider_id>`.

---

## 3. What Happens When an Expired Offer Is Accepted
- In `accept_offer` (`backend/app/services/dispatch_service.py`), `offer.expires_at <= utcnow()` is checked inside the locked transaction.
- If expired, `offer.status` is updated to `OfferStatus.EXPIRED`, committed, and the endpoint raises `AppError("OFFER_EXPIRED", ..., 410)`.
- Background expiry (`expire_stale_offers` in `backend/app/services/dispatch_service.py`) periodically marks timed-out `PENDING` offers as `EXPIRED` and calls `process_dispatch_for_order` to offer the order to the next nearest eligible rider (excluding riders in `prior_offers`).

---

## 4. How Location Ingestion Scales
- `POST /api/riders/{id}/location` (`backend/app/api/routes/riders.py` -> `update_rider_location` in `backend/app/services/location_service.py`) writes coordinates to Redis GEO (`riders:geo`) and metadata (`lat`, `lng`, `last_seen_at`, `capacity`, `active_assignments_count`) to a TTL hash (`rider:meta:<rider_id>`) via a single Redis pipeline.
- **Zero PostgreSQL writes per 5-second ping:** PostgreSQL is only queried for active orders assigned to that rider to publish Pub/Sub tracking events.
- **Offline Exclusion & Stale GEO Cleanup:** `find_nearby_online_riders` (`backend/app/services/location_service.py`) runs `GEOSEARCH` sorted `ASC` and skips any rider whose `rider:meta:<id>` is missing or whose `last_seen_at` is older than `RIDER_OFFLINE_SECONDS` (60s), removing stale entries from `riders:geo` with `ZREM`.

---

## 5. Why PostgreSQL and Redis Are Both Used
- **PostgreSQL (Source of Truth):** Provides ACID transactions, `SELECT ... FOR UPDATE` row locks, unique constraints (`assignments.order_id`, `idempotency_keys`, `payment_events.event_id`), and check constraints (`riders.active_assignments_count <= capacity`) for financial, order, and assignment integrity.
- **Redis (High-Frequency & Real-Time Layer):** Handles 5-second rider GPS writes (`GEOADD`), nearest-rider spatial queries (`GEOSEARCH`), asynchronous job queuing (`XADD` / `XREADGROUP` / `XAUTOCLAIM` on `stream:dispatch`), and cross-instance SSE fan-out (`PUBLISH` / `SUBSCRIBE` on `track:order:<id>`).

---

## 6. How the Transactional Outbox Works
- When a restaurant marks an order `READY` in `transition_order_status` (`backend/app/services/order_service.py`), an `OutboxEvent` row (`event_type="ORDER_READY_FOR_DISPATCH"`) is inserted **in the same PostgreSQL transaction** as `order.status = OrderStatus.READY`.
- This guarantees the dispatch event is never lost if the API crashes before publishing to Redis, and never published if the DB transaction rolls back.
- The worker's `publish_pending_outbox_events` (`backend/app/services/dispatch_service.py`) selects unpublished rows (`FOR UPDATE SKIP LOCKED`), creates `DispatchJob` if missing, `XADD`s to `stream:dispatch`, and sets `published_at`.

---

## 7. How Redis Stream Recovery Works
- `run_worker_cycle` in `backend/app/workers/dispatch_worker.py` performs two recovery mechanisms on every cycle:
  1. **PEL Reclaim (`XAUTOCLAIM`):** Reclaims unacknowledged messages from `stream:dispatch` (consumer group `dispatch_workers`) that have been idle for `> 5000ms` (e.g., after a worker crash before `XACK`), re-runs `process_dispatch_for_order`, and `XACK`s them.
  2. **Database Job Recovery (`recover_pending_dispatch_jobs`):** Scans `dispatch_jobs` in `PENDING` or `OFFERED` state whose `next_retry_at` has elapsed and re-runs `process_dispatch_for_order`.

---

## 8. How Payment Webhook Signatures Are Verified
- `POST /api/payments/webhook` (`backend/app/api/routes/payments.py`) reads the exact raw request bytes (`await request.body()`) and passes them to `process_payment_webhook` (`backend/app/services/payment_service.py`).
- `parse_and_verify_signature` parses `X-Signature: t=<unix>,v1=<hex>`, checks `abs(now - timestamp) <= PAYMENT_WEBHOOK_TOLERANCE_SECONDS` (300s), computes `HMAC-SHA256(PAYMENT_WEBHOOK_SECRET, "<timestamp>.<raw_body>")`, and compares with `hmac.compare_digest`.
- `process_payment_webhook` verifies `round(event.data.amount * 100) == order.total_cents` and inserts `event.id` into `payment_events` (`unique=True`) for idempotent replay protection.

---

## 9. How SSE Tracking Works
- `GET /api/orders/{id}/track` (`backend/app/api/routes/tracking.py`, `track_order`) authenticates the user via `Authorization: Bearer` or `?token=` and enforces ownership via `_authorize_order_view`.
- It immediately emits `event: snapshot` from `build_tracking_snapshot` (`backend/app/services/tracking_service.py`), then subscribes to Redis Pub/Sub channel `track:order:<order_id>`.
- Whenever `update_rider_location` (`location_service.py`), `accept_offer` (`dispatch_service.py`), or `transition_order_status` (`order_service.py`) publishes an event, `track_order` rebuilds the snapshot (including `calculate_eta_minutes` using `haversine_km`) and streams `event: update`.

---

## 10. How AI Responses Remain Grounded
- `ask_support` in `backend/app/ai/support_agent.py` calls `_load_authorized_order(db, order_id, user)` **before** any tool or LLM invocation, preventing cross-customer data access.
- When `LLM_API_KEY` is configured, it sends OpenAI-compatible tool definitions (`get_order_details`, `get_order_tracking`, `get_order_payment_status`, `get_order_delay_reason`) and pins `order_id` to the authorized order on every tool execution.
- If `LLM_API_KEY` is unset or the LLM provider fails, `_build_grounded_fallback_answer` executes all four backend tools directly and formats a deterministic response from actual database/Redis values, persisting the delay classification (`DelayReason`) to `delay_classifications`.

---

## 11. Bonus Engineering Enhancements

### Distributed Redis Rate Limiting (`backend/app/core/rate_limiter.py`)
- Uses a single-key atomic Lua script (`INCR` + `EXPIRE` + `TTL`) in `enforce_rate_limit`, returning `429 RATE_LIMIT_EXCEEDED` with `Retry-After`.
- Limits authenticated endpoints by actor ID (`order_create`, `rider_location`, `offer_accept`, `support_ask`) and unauthenticated `login`/`register` by client IP, while exempting `/health`, `/docs`, `/api/payments/webhook`, and `/api/eval/actors`. Fails open on Redis errors.

### Surge-Aware Dispatch (`backend/app/services/surge_service.py`)
- `get_regional_pending_counts` caches regional pending `READY` counts (~2.7 km grid cells) for `SURGE_CACHE_TTL_SECONDS` (10s).
- `prioritize_order_ids_by_surge` ranks jobs by `demand_ratio + (wait_seconds / 60) * SURGE_WAIT_WEIGHT_PER_MIN`, preventing starvation of low-demand orders.
- `process_dispatch_for_order` (`dispatch_service.py`) tries `DISPATCH_RADIUS_KM` first and expands up to `SURGE_MAX_RADIUS_KM` (12 km) when local supply is insufficient.

### Two-Order Route Batching (`backend/app/services/batch_service.py`)
- `evaluate_batch_compatibility` checks pickup proximity (`<= BATCH_MAX_PICKUP_DISTANCE_KM`, 2 km) and evaluates all valid pickup-before-delivery sequences (`P1->P2->D1->D2`, `P2->D1->D2`, etc.) using Haversine distance.
- Rejects batches whose extra detour exceeds `BATCH_MAX_DETOUR_KM` (3 km) in both `process_dispatch_for_order` and `accept_offer` while preserving independent order IDs, tracking, and ETAs.

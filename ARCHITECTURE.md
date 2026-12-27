# Tomato Live — System Architecture & Technical Design

This document describes the verified architecture, data model, concurrency guarantees, real-time streaming, and bonus systems of **Tomato Live**.

---

## 1. System Architecture Overview

```mermaid
flowchart TB
    subgraph Client["Frontend (React 18 + TypeScript + Vite + Leaflet + Recharts)"]
        C1["Customer Portal"]
        C2["Restaurant Portal"]
        C3["Rider Portal"]
        C4["Admin / Ops Portal"]
    end

    subgraph API["FastAPI Modular Monolith (backend/app/main.py)"]
        R1["Auth & RBAC (/api/auth/*)"]
        R2["Orders & Idempotency (/api/orders/*)"]
        R3["Payments Webhook (/api/payments/*)"]
        R4["Rider Locations & Offers (/api/riders/*)"]
        R5["SSE Tracking (/api/orders/:id/track)"]
        R6["AI Support (/api/support/ask)"]
        R7["Admin & Eval (/api/admin/*, /api/eval/actors)"]
        RL["Redis Lua Rate Limiter (rate_limiter.py)"]
    end

    subgraph Worker["Async Dispatch Worker (workers/dispatch_worker.py)"]
        W1["Outbox Publisher"]
        W2["Redis Stream Consumer (XREADGROUP / XAUTOCLAIM)"]
        W3["Surge Prioritizer (surge_service.py)"]
        W4["Route Batching Evaluator (batch_service.py)"]
        W5["30s Offer Expiry & Job Recovery"]
    end

    subgraph Data["Persistence & Messaging"]
        PG[("PostgreSQL 16 (Source of Truth)")]
        RD[("Redis 7 / Upstash TLS (GEO, Streams, Pub/Sub, Rate Limits)")]
    end

    LLM["Groq OpenAI-Compatible API (openai/gpt-oss-120b)"]

    Client -->|"REST (JWT) + SSE"| API
    API --> RL --> RD
    API --> PG
    API --> RD
    API -->|"Tool Calling"| LLM
    Worker --> PG
    Worker --> RD
    RD -->|"Pub/Sub track:order:id"| R5
```

---

## 2. Deployment Topologies

### Local Docker Compose Architecture (`docker-compose.yml`)
- **5 containers:** `postgres` (`postgres:16-alpine`), `redis` (`redis:7-alpine`), `backend` (`alembic upgrade head && uvicorn`), `worker` (`python -m app.workers.dispatch_worker`, `depends_on: backend healthy`), and `frontend` (`nginx:1.27-alpine`).
- `RUN_EMBEDDED_WORKER=false` so the dispatch loop runs in its own dedicated `worker` container.

### Deployed Cloud Architecture (Render Free + Neon + Upstash + Vercel)
- **Frontend:** Vercel (`https://tomato-live-olive.vercel.app`) serving the Vite SPA with `frontend/vercel.json` rewrites and `VITE_API_BASE_URL=https://tomato-live-4ba6.onrender.com`.
- **Backend + Embedded Worker:** Single Render Free Docker web service (`backend/Dockerfile` → `backend/start.sh` running `alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"`). `RUN_EMBEDDED_WORKER=true` runs `_embedded_worker_loop` (`backend/app/main.py`) with `WORKER_POLL_INTERVAL_SECONDS=5.0` and exponential failure backoff.
- **PostgreSQL:** Neon PostgreSQL (`DATABASE_URL` with `?ssl=require` for `asyncpg`, `SYNC_DATABASE_URL` with `?sslmode=require` for Alembic/`psycopg`).
- **Redis:** Upstash Redis over TLS (`rediss://`) for GEO, Streams, TTL hashes, rate-limiting Lua scripts, and SSE Pub/Sub.
- **AI Provider:** Groq OpenAI-compatible Chat Completions API (`openai/gpt-oss-120b`) with deterministic grounded fallback.

---

## 3. Database Entity Relationship Diagram

```mermaid
erDiagram
    users ||--o| customers : "has profile"
    users ||--o| restaurants : "owns"
    users ||--o| riders : "has profile"
    restaurants ||--o{ menu_items : "offers"
    customers ||--o{ orders : "places"
    restaurants ||--o{ orders : "receives"
    riders ||--o{ orders : "assigned_rider_id"
    orders ||--o{ order_items : "contains"
    menu_items ||--o{ order_items : "referenced_by"
    orders ||--o{ order_status_history : "logs"
    customers ||--o{ idempotency_keys : "owns"
    orders ||--|| idempotency_keys : "deduplicates"
    orders ||--|| payments : "has"
    orders ||--o{ payment_events : "records"
    orders ||--|| dispatch_jobs : "tracked_by"
    orders ||--o{ rider_offers : "offered_via"
    riders ||--o{ rider_offers : "receives"
    orders ||--o| assignments : "at_most_one"
    riders ||--o{ assignments : "fulfills"
    orders ||--o{ delay_classifications : "classified_into"
```

---

## 4. Data Model & Database Constraints

Defined in `backend/app/models/` and managed by Alembic (`0001_phase1`–`0004_phase4`, 16 domain tables + `alembic_version`):
- **`assignments`:** `UNIQUE(order_id)` guarantees at most one active assignment per order at the database level.
- **`riders`:** Check constraints `capacity >= 1`, `active_assignments_count >= 0`, and `active_assignments_count <= capacity` enforce capacity limits even under concurrent updates.
- **`idempotency_keys`:** `UNIQUE(customer_id, idempotency_key)` + SHA-256 `request_hash` prevents duplicate order creation under concurrent retries.
- **`payment_events`:** `UNIQUE(event_id)` guarantees idempotent webhook processing.
- **`dispatch_jobs`:** `UNIQUE(order_id)` tracks per-order dispatch state (`PENDING`, `OFFERED`, `ASSIGNED`, `FAILED`, `CANCELLED`).
- **`outbox_events`:** Transactional outbox table storing `ORDER_READY_FOR_DISPATCH` events until published to Redis Streams.

---

## 5. Order Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> PLACED: POST /api/orders (Idempotency-Key)
    PLACED --> ACCEPTED: Restaurant accepts (requires payment_status == SUCCEEDED)
    ACCEPTED --> READY: Restaurant marks ready (writes OutboxEvent)
    READY --> PICKED_UP: Assigned rider picks up
    PICKED_UP --> DELIVERED: Assigned rider delivers (releases capacity)
    PLACED --> CANCELLED: Customer/Restaurant/Admin cancels
    ACCEPTED --> CANCELLED: Customer/Restaurant/Admin cancels
    READY --> CANCELLED: Customer/Restaurant/Admin cancels (releases capacity & cancels offers)
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Illegal transitions return `400 ILLEGAL_STATE_TRANSITION`, unpaid acceptance returns `400 PAYMENT_REQUIRED`, and post-pickup cancellation returns `400 CANCELLATION_NOT_ALLOWED`.

---

## 6. Asynchronous Dispatch Sequence

```mermaid
sequenceDiagram
    participant Rest as Restaurant
    participant API as FastAPI (order_service)
    participant PG as PostgreSQL
    participant W as Dispatch Worker
    participant RD as Redis (Stream + GEO)
    participant Rider as Rider Client

    Rest->>API: POST /api/orders/{id}/status (READY)
    API->>PG: BEGIN; UPDATE orders=READY; INSERT outbox_events; COMMIT
    API-->>Rest: 200 OK (non-blocking)
    W->>PG: SELECT outbox_events FOR UPDATE SKIP LOCKED
    W->>RD: XADD stream:dispatch (order_id)
    W->>PG: UPDATE outbox_events.published_at
    W->>RD: XREADGROUP stream:dispatch
    W->>RD: GEOSEARCH riders:geo (ASC) + filter >60s offline
    W->>PG: INSERT rider_offers (expires_at = now + 30s)
    Rider->>API: POST /api/riders/{id}/offers/{offerId}/accept
    API->>PG: Lock Order -> Rider -> Offer; atomic conditional UPDATEs; INSERT assignments; COMMIT
    API->>RD: PUBLISH track:order:{id} (rider_assigned)
```

---

## 7. Core Engineering Mechanisms & Source References

- **Transactional Outbox (`order_service.py` → `transition_order_status`; `dispatch_service.py` → `publish_pending_outbox_events`):** Guarantees no dispatch job is lost between DB commit and Redis Stream publication.
- **PostgreSQL Locking & Double-Assignment Prevention (`dispatch_service.py` → `accept_offer`):** Locks `Order → Rider → RiderOffer` in deterministic order using `.with_for_update()`, followed by atomic conditional `UPDATE`s (`assigned_rider_id IS NULL` and `active_assignments_count < capacity`) plus `UNIQUE(order_id)` on `assignments`.
- **Redis GEO Location Ingestion & Offline Exclusion (`location_service.py` → `update_rider_location`, `find_nearby_online_riders`):** 5-second GPS pings write to Redis GEO (`riders:geo`) and TTL hash (`rider:meta:{id}`), avoiding Postgres writes. Riders unseen for `> 60s` (`RIDER_OFFLINE_SECONDS`) are excluded and purged from `riders:geo` via `ZREM`.
- **Redis Streams & Recovery (`dispatch_worker.py` → `run_worker_cycle`, `wait_for_dependencies_and_schema`; `dispatch_service.py` → `recover_pending_dispatch_jobs`):** Uses consumer group `dispatch_workers` on `stream:dispatch`, `XAUTOCLAIM` (`min_idle_time=5000`) for crashed workers, and DB retry recovery for `PENDING`/`OFFERED` jobs.
- **Offer Expiration & Late Acceptance (`dispatch_service.py` → `expire_stale_offers`, `accept_offer`):** Expired `PENDING` offers are swept and re-dispatched to the next nearest eligible rider; late acceptance returns `410 OFFER_EXPIRED`.
- **SSE & Redis Pub/Sub (`tracking.py` → `track_order`; `tracking_service.py` → `build_tracking_snapshot`, `calculate_eta_minutes`):** Streams `snapshot` then Pub/Sub-driven `update` events on `track:order:{id}` with Haversine-based approximate ETA recalculation.
- **Payment Webhook Verification (`payment_service.py` → `parse_and_verify_signature`, `process_payment_webhook`):** Validates `X-Signature: t=<unix>,v1=<hex>` via `HMAC-SHA256(secret, "<timestamp>.<raw_body>")` over exact raw request bytes, checks timestamp tolerance (`300s`) and amount match, and deduplicates `event_id` in `payment_events`.
- **AI Support Grounding (`ai/support_agent.py` → `ask_support`):** Verifies order ownership upfront (`_load_authorized_order`), pins `order_id` on every tool call (`get_order_details`, `get_order_tracking`, `get_order_payment_status`, `get_order_delay_reason`), persists `DelayClassification`, and falls back deterministically if the LLM provider fails.
- **Distributed Rate Limiting (`core/rate_limiter.py` → `enforce_rate_limit`):** Atomic Redis Lua script (`INCR` + `EXPIRE` + `TTL`), rightmost `X-Forwarded-For` anti-spoofing, fails open on Redis errors, exempts `/health`, `/docs`, webhooks, and `/api/eval/actors`.
- **Surge-Aware Dispatch (`services/surge_service.py`):** Caches ~2.7 km regional pending counts (`10s` TTL), prioritizes orders by `demand_ratio + wait_bonus` to prevent starvation, and expands radius from `5.0 km` up to `12.0 km` (`ENABLE_SURGE_DISPATCH`).
- **Two-Order Route Batching (`services/batch_service.py` → `evaluate_batch_compatibility`):** Checks pickup proximity (`<= 2.0 km`), evaluates all pickup-before-delivery sequences via Haversine, and rejects detours `> 3.0 km` (`ENABLE_ROUTE_BATCHING`) in both dispatch and `accept_offer`.

---

## 8. Scalability, Trade-offs & Known Limitations
- **Why PostgreSQL + Redis:** PostgreSQL guarantees ACID integrity for money, idempotency, and assignments; Redis handles high-frequency 5s GPS writes, GEO radius queries, Streams, rate limits, and SSE fan-out.
- **Trade-offs:** On Render Free + Upstash Free, `RUN_EMBEDDED_WORKER=true` and `WORKER_POLL_INTERVAL_SECONDS=5.0` conserve memory and Redis commands (~5s dispatch latency vs. ~0.2s with a dedicated worker).
- **Known Limitations:**
  1. Route batching governs assignment compatibility only; `calculate_eta_minutes` computes independent per-order ETAs rather than multi-stop waypoint ETAs.
  2. Replayed payment webhooks return `200 {"status": "already_processed"}` (idempotent ack) while blocking duplicate state changes.
  3. Render Free sleeps when idle (~30–50s cold-start on first wake).

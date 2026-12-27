# Tomato Live — Real-Time Food Delivery & Dispatch Platform

**Tomato Live** is a production-quality, full-stack real-time food delivery, rider dispatch, order management, and live tracking platform designed to handle **50,000+ orders/day**, prevent duplicate rider assignments under concurrency, and stream live delivery updates via Server-Sent Events (SSE).

### Live Deployment URLs & Documentation
- **Frontend (Vercel):** https://tomato-live-olive.vercel.app
- **Backend API (Render):** https://tomato-live-4ba6.onrender.com
- **Swagger / OpenAPI Docs:** https://tomato-live-4ba6.onrender.com/docs
- **GitHub Repository:** https://github.com/Vinyaaggarwal/Tomato-Live
- **Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)
- **Code Walkthrough:** [WALKTHROUGH.md](WALKTHROUGH.md)
- **AI Usage Log:** [AI_USAGE_LOG.md](AI_USAGE_LOG.md)

### Problem Statement & Overview
Tomato Live solves real-time food delivery dispatch at scale: ingesting 5-second rider GPS updates without overloading PostgreSQL, matching `READY` orders to nearby online riders asynchronously, preventing double-assignments and capacity violations under concurrent offer acceptance, streaming live tracking via SSE, verifying raw-body HMAC payment webhooks, and providing grounded AI order support.

### Requirement Compliance Status

| Category | Feature | Status |
| :--- | :--- | :--- |
| **M1** | JWT Authentication, 4 Roles (`CUSTOMER`, `RESTAURANT`, `RIDER`, `ADMIN`), RBAC, Error Envelope | **Implemented & Verified** |
| **M2** | Order State Machine (`PLACED→ACCEPTED→READY→PICKED_UP→DELIVERED`), Cancellation, `Idempotency-Key` | **Implemented & Verified** |
| **M3** | Rider Location Ingestion (`POST /api/riders/:id/location`), Redis GEO, 60s Offline Exclusion | **Implemented & Verified** |
| **M4** | Concurrent Async Dispatch (Outbox + Redis Streams + `30s` Offer TTL + Locking + Recovery) | **Implemented & Verified** |
| **M5** | SSE Real-Time Tracking (`GET /api/orders/:id/track`) + Redis Pub/Sub + Haversine ETA | **Implemented & Verified** |
| **M6** | Signed & Idempotent Payment Webhook (`HMAC-SHA256` raw body) + Server-Signed Mock Provider | **Implemented & Verified** |
| **M7** | AI Support (`POST /api/support/ask`) with Groq LLM Tool Calling & Delay Classification | **Implemented & Verified** |
| **G1 / Eval** | `POST /api/eval/actors` (`EVAL_MODE=true`), OpenAPI `/docs`, Simulator | **Implemented & Verified** |
| **G2 / UI** | 4 Role-Based React Portals + Landing Page + Leaflet Live Maps + Recharts Analytics | **Implemented & Verified** |
| **Bonus 1** | Distributed Redis Lua Rate Limiting (`ENABLE_RATE_LIMITING=true`) | **Implemented & Verified Live** |
| **Bonus 2** | Surge-Aware Dispatch & Radius Expansion (`ENABLE_SURGE_DISPATCH=true`) | **Implemented & Verified Live** |
| **Bonus 3** | Two-Order Route Batching (`ENABLE_ROUTE_BATCHING=true`) | **Implemented & Verified Live** |

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                React + TypeScript + Tailwind + Leaflet + Recharts       │
│   Customer Portal  │  Restaurant Portal  │  Rider Portal  │ Admin Ops   │
└─────────┬────────────────────┬───────────────────┬──────────────┬───────┘
          │ REST (JWT)         │                   │ 5s GPS Pings │ SSE
          ▼                    ▼                   ▼              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                     FastAPI Modular Monolith (/api/*)                   │
│  Auth/RBAC • Orders (Idempotency) • Payments (HMAC) • Tracking (SSE)    │
│  AI Support (LLM Tool Calling) • Admin Analytics • Eval Hooks           │
└───────────────┬───────────────────────────────────┬─────────────────────┘
                │                                   │
                ▼                                   ▼
┌───────────────────────────────┐   ┌─────────────────────────────────────┐
│   PostgreSQL 16 (Truth)       │   │           Redis 7                   │
│ - Orders, Items, History      │   │ - GEO (riders:geo)                  │
│ - Payments, PaymentEvents     │   │ - Hash TTL (rider:meta:<id>)        │
│ - IdempotencyKeys             │   │ - Streams (stream:dispatch)         │
│ - RiderOffers, Assignments    │   │ - Pub/Sub (track:order:<id>)        │
│ - OutboxEvents, DispatchJobs  │   └──────────────────┬──────────────────┘
└───────────────┬───────────────┘                      │
                │         ┌────────────────────────────┘
                ▼         ▼
     ┌─────────────────────────────┐
     │  Async Dispatch Worker      │
     │ - Publishes Outbox -> Stream│
     │ - Nearest-rider GEO search  │
     │ - 30s Offer TTL & Re-queue  │
     └─────────────────────────────┘
```

---

## Technology Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2, JWT (`python-jose`), Bcrypt (`passlib`), `httpx`, Pytest.
- **Data & Messaging:** PostgreSQL 16, Redis 7 (GEO, Streams, Pub/Sub, Hashes).
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, React Router, Axios, Leaflet + OpenStreetMap, Recharts, Lucide React, Framer Motion.
- **AI Support:** Groq / OpenAI-compatible LLM tool calling (`get_order_details`, `get_order_tracking`, `get_order_payment_status`, `get_order_delay_reason`).
- **Deployment:** Docker & Docker Compose (`postgres`, `redis`, `backend`, `worker`, `frontend`).

---

## Database Schema

Normalized PostgreSQL tables managed by Alembic (`backend/migrations/versions/`):
1. `users` — Credentials, role (`CUSTOMER`, `RESTAURANT`, `RIDER`, `ADMIN`), active flag.
2. `customers` — Customer profiles & default coordinates.
3. `restaurants` — Owner reference, location (`lat`, `lng`), open status, prep time.
4. `menu_items` — Restaurant catalog, prices in cents, availability.
5. `riders` — Vehicle type, `capacity`, `active_assignments_count` (with DB check constraints `0 <= active_assignments_count <= capacity`).
6. `orders` — Order lifecycle (`PLACED → ACCEPTED → READY → PICKED_UP → DELIVERED | CANCELLED`), payment status, total, coordinates.
7. `order_items` — Line items with price snapshots.
8. `order_status_history` — Audit log of every state transition.
9. `idempotency_keys` — `UNIQUE(customer_id, idempotency_key)` + SHA-256 `request_hash`.
10. `payments` & `payment_events` — `UNIQUE(order_id)` on `payments`, `UNIQUE(event_id)` on `payment_events`.
11. `outbox_events` — Transactional outbox for reliable `ORDER_READY_FOR_DISPATCH` emission.
12. `dispatch_jobs` — `UNIQUE(order_id)` tracking dispatch attempts and retry backoff.
13. `rider_offers` — Time-limited 30s offers (`PENDING`, `ACCEPTED`, `REJECTED`, `EXPIRED`, `CANCELLED`).
14. `assignments` — `UNIQUE(order_id)` enforcing at most one active assignment per order at the database level.
15. `delay_classifications` — Stored delay classifications for AI support and admin analytics.

---

## Local Setup & Docker Compose

### Option 1: Docker Compose (Recommended)
```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API & Swagger Docs: `http://localhost:8000/docs`

### Option 2: Manual Local Development
**Backend:**
```bash
cd backend
uv venv --python 3.12 .venv
.venv\Scripts\activate  # or source .venv/bin/activate
uv pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
**Dispatch Worker (separate terminal):**
```bash
cd backend
python -m app.workers.dispatch_worker
```
**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

---

## Environment Variables

See `.env.example` for all supported variables:
- `DATABASE_URL` / `SYNC_DATABASE_URL`: PostgreSQL connection strings.
- `REDIS_URL`: Redis connection string (`redis://localhost:6379/0`).
- `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`: JWT configuration.
- `PAYMENT_WEBHOOK_SECRET`: Must be `whsec_aiopen_r2_test` for evaluation/deployment.
- `EVAL_MODE`: Set `true` on hackathon deployments to enable `POST /api/eval/actors`.
- `DISPATCH_RADIUS_KM`, `OFFER_TTL_SECONDS`, `RIDER_OFFLINE_SECONDS`, `AVERAGE_RIDER_SPEED_KMH`.
- `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`: Groq or OpenAI-compatible LLM provider.

---

## Demo Credentials

Run `python scripts/seed.py` (with backend running) to create demo accounts:

| Role | Email | Password |
| :--- | :--- | :--- |
| **CUSTOMER** | `customer@tomato.live` | `demo1234` |
| **RESTAURANT** | `restaurant@tomato.live` | `demo1234` |
| **RIDER** | `rider@tomato.live` | `demo1234` |
| **ADMIN** | `admin@tomato.live` | `demo1234` |

---

## Required API Endpoints & Contracts

| Endpoint | Method | Auth / Header | Contract Highlights |
| :--- | :--- | :--- | :--- |
| `/api/orders` | `POST` | `CUSTOMER` + `Idempotency-Key` | Returns `{id, status, total, ...}`; `201` created, `200` idempotent replay, `409` payload mismatch |
| `/api/orders/{id}/status` | `POST` | Role-authorized | Enforces `PLACED→ACCEPTED→READY→PICKED_UP→DELIVERED` & pre-pickup `CANCELLED` |
| `/api/orders/{id}` | `GET` | Owner / Admin | Enforces ownership (`403` otherwise) |
| `/api/riders/{id}/location` | `POST` | `RIDER` / `ADMIN` | Body `{lat, lng}` → Redis GEO + TTL hash |
| `/api/riders/{id}/offers` | `GET` | `RIDER` / `ADMIN` | Returns `{"offers": [{"offer_id", "order_id", ...}]}` |
| `/api/riders/{id}/offers/{offerId}/accept` | `POST` | `RIDER` / `ADMIN` | Atomic lock + capacity check; `410` if expired, `409` if already assigned |
| `/api/orders/{id}/track` | `GET` | Owner / Admin (`Bearer` or `?token=`) | `text/event-stream` emitting `snapshot` + `update` events |
| `/api/payments/webhook` | `POST` | `X-Signature: t=<ts>,v1=<hex>` | `HMAC-SHA256` over `"<ts>.<raw_body>"`; verifies timestamp, amount, and `event_id` |
| `/api/support/ask` | `POST` | Owner / Admin | Executes `get_order_details`, `get_order_tracking`, `get_order_payment_status`, `get_order_delay_reason` |
| `/api/eval/actors` | `POST` | `EVAL_MODE=true` | Creates real DB `riders`, `restaurants`, `customers` with JWTs |
| `/docs` | `GET` | Public | Swagger / OpenAPI 3 documentation |

---

## Key Architectural Guarantees

### 1. Order State Machine & Idempotency
- `POST /api/orders` requires an `Idempotency-Key` header. The `(customer_id, idempotency_key)` pair and canonical SHA-256 `request_hash` are stored atomically; concurrent duplicate requests return the original order, while payload mismatches return `409 IDEMPOTENCY_KEY_CONFLICT`.
- Transitions follow `PLACED → ACCEPTED → READY → PICKED_UP → DELIVERED`. `ACCEPTED` is blocked until `payment_status == "SUCCEEDED"`. Cancellation is allowed only before pickup.

### 2. Payment Webhook Verification
- `POST /api/payments/webhook` validates `X-Signature: t=<unix>,v1=<hex>` using `HMAC-SHA256(secret, "<timestamp>.<raw_body>")` over the exact raw request body, checks timestamp freshness, verifies `amount` matches `order.total_cents`, and deduplicates `event_id` via `payment_events`.

### 3. Location Storage Strategy (Redis GEO)
- `POST /api/riders/{id}/location` writes coordinates to Redis GEO (`riders:geo`) and metadata (`last_seen_at`, `capacity`) to `rider:meta:{id}` with TTL—never writing 5-second pings to PostgreSQL.
- Riders with `last_seen_at` older than `60s` are excluded from `GEOSEARCH` dispatch candidates.

### 4. Concurrent Dispatch & Offer Timeouts
- Marking an order `READY` inserts an `OutboxEvent` in the same DB transaction.
- The worker publishes outbox events to Redis Stream `stream:dispatch`, finds the nearest eligible online rider with `active_assignments_count < capacity`, and creates a 30s `RiderOffer`.
- `POST /api/riders/{id}/offers/{offerId}/accept` locks `Order → Rider → RiderOffer` in consistent order, revalidates status/expiry/capacity, executes atomic conditional `UPDATE`s on `orders` and `riders`, and creates `Assignment` (`UNIQUE(order_id)`).
- Expired offers are marked `EXPIRED` by the worker and re-offered to the next nearest eligible rider.

### 5. SSE Live Tracking & ETA
- `GET /api/orders/{id}/track` streams an initial `snapshot` followed by real-time `update` events via Redis Pub/Sub (`track:order:{id}`).
- Approximate ETA is calculated from Haversine distance, configurable `AVERAGE_RIDER_SPEED_KMH`, and prep/pickup buffers, recalculating on every rider location update.

### 6. AI Support Tool Calling
- `POST /api/support/ask` enforces order ownership upfront and executes grounded tools (`get_order_details`, `get_order_tracking`, `get_order_payment_status`, `get_order_delay_reason`).
- Delays are classified into `RESTAURANT_PREPARATION_DELAY`, `NO_RIDER_AVAILABLE`, `RIDER_PICKUP_DELAY`, `DELIVERY_DELAY`, or `UNKNOWN` and stored for admin analytics.

### 7. Evaluation Endpoint
- `POST /api/eval/actors` (enabled when `EVAL_MODE=true`) creates real database riders, restaurants, and customers with valid JWT tokens.

### 8. Bonus Engineering Features (Feature-Flagged)
- **Distributed Rate Limiting (`ENABLE_RATE_LIMITING=true`):** Atomic Redis Lua script (`backend/app/core/rate_limiter.py`) limiting login/register by IP (`10/min`) and orders/locations/offers/support by actor ID (`60/min`, `10/min` for AI support), returning `429` with `Retry-After` while exempting `/health`, `/docs`, webhooks, and `/api/eval/actors`.
- **Surge-Aware Dispatch (`ENABLE_SURGE_DISPATCH=true`):** Regional demand scoring (`backend/app/services/surge_service.py`) combining cached regional pending demand with wait-time fairness (`SURGE_WAIT_WEIGHT_PER_MIN=0.5`) and bounded radius expansion up to `SURGE_MAX_RADIUS_KM=12.0`.
- **Two-Order Route Batching (`ENABLE_ROUTE_BATCHING=true`):** Haversine detour evaluation (`backend/app/services/batch_service.py`) comparing valid pickup-before-delivery sequences and rejecting batches exceeding `BATCH_MAX_PICKUP_DISTANCE_KM=2.0` or `BATCH_MAX_DETOUR_KM=3.0`.

---

## Simulation & Testing

For a detailed code-level explanation of concurrency, locking, outbox, Redis Streams, SSE, and AI grounding, see [WALKTHROUGH.md](WALKTHROUGH.md).

### Run Concurrent Load Simulator (100 Riders, 300 Orders)
```bash
python scripts/simulator.py --base-url http://localhost:8000 --riders 100 --restaurants 10 --customers 300 --orders 300 --capacity 2 --duration-seconds 30 --timeout-seconds 90
```

### Verified Benchmark Results (Local Docker: PostgreSQL 16 + Redis 7 + Independent Worker)
Configuration: `100` riders (`capacity=2`, `10%` offline), `10` restaurants, `300` customers, `300` orders over `30s` generation window, `5%` simulated offer skip.

| Metric | Baseline (No Bonus Flags) | With All 3 Bonus Flags Enabled |
| :--- | :--- | :--- |
| Automated test suite | `25/25` passed | **`34/34` passed** (`33` unit/stress + `1` real Postgres+Redis) |
| Total wall-clock completion time | `46s` | **`78s`** (within 2-min window; cumulative DB) |
| Total orders created / paid / delivered | `300 / 300 / 300` | **`300 / 300 / 300`** |
| Duplicate assignments | `0` | **`0`** |
| Capacity violations | `0` | **`0`** |
| Avg READY→offer latency | `6,428.52 ms` (P95: `11,441.04 ms`) | `13,721.07 ms` (P95: `28,215.90 ms`) |
| Avg READY→accept latency | `7,010.82 ms` (P95: `12,641.37 ms`) | `16,246.60 ms` (P95: `35,853.24 ms`) |
| API 5xx error rate | `0.0% (0/3,461)` | **`0.0% (0/3,562)`** |

*(Note: These numbers are from the local Docker Compose PostgreSQL 16 + Redis 7 + independent worker stack.)*

### Verified Live Cloud Benchmark (Render Free + Neon PostgreSQL + Upstash Redis TLS + Embedded Worker)
Configuration: `5` riders (`capacity=2`, `10%` offline), `2` restaurants, `10` customers, `10` orders over `10s` generation window.

| Metric | `poll_interval=15.0s` | `poll_interval=5.0s` (Bonuses Enabled) |
| :--- | :--- | :--- |
| Wall-clock completion time | `44s` | **`58s`** |
| Total orders created / paid / delivered | `10 / 10 / 10` | **`10 / 10 / 10`** |
| Duplicate assignments | `0` | **`0`** |
| Capacity violations | `0` | **`0`** |
| Avg READY→offer latency | `17,425.70 ms` (P95 `23,959.84 ms`) | `18,319.16 ms` (P95 `25,742.31 ms`) |
| Avg READY→accept latency | `18,221.28 ms` (P95 `24,613.06 ms`) | `19,328.33 ms` (P95 `27,066.06 ms`) |
| Max READY→accept latency | `26,518.25 ms` | `28,749.80 ms` |
| API 5xx error rate | `0.0% (0/153)` | **`0.0% (0/143)`** |

Live cloud bonus demonstrations on Render + Upstash (`verify_live_bonuses.py`):
- **Rate Limiting:** `12` requests to `/api/support/ask` → `[200×10, 429, 429]` with `Retry-After: 49` and `RATE_LIMIT_EXCEEDED`.
- **Surge Radius Expansion:** `8.0 km` rider matched outside `5.0 km` base radius; `GET /api/admin/dispatch` recorded `radius_expansions_count: 1`.
- **Two-Order Route Batching:** Opposite-direction order rejected from batching; compatible northbound pair batched onto one `capacity=2` rider and delivered independently.

*(Note: The full 100-rider / 300-order benchmark was executed on local Docker Compose PostgreSQL 16 + Redis 7 rather than the Render Free / Upstash Free cloud tier to avoid free-tier CPU/RAM throttling and command exhaustion.)*

### Run Backend Test Suite
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
To include real PostgreSQL + Redis integration tests:
```bash
TEST_POSTGRES_URL=postgresql+asyncpg://tomato:tomato@localhost:5432/tomato_live TEST_REDIS_URL=redis://localhost:6379/0 pytest -v
```

---

## Deployment Notes
- **Railway / Render:** Deploy `backend/` (with `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`) and a second service for `python -m app.workers.dispatch_worker`, connected to managed PostgreSQL and Redis.
- **Vercel:** Deploy `frontend/` with `VITE_API_BASE_URL` pointing to the backend URL.
- **Known Limitations:**
  - In-memory simulation state (`SimulationService`) is per-API-instance; for multi-replica admin simulation control, use the CLI `scripts/simulator.py`.
  - Route batching governs assignment compatibility; `calculate_eta_minutes` computes independent per-order Haversine ETAs rather than multi-stop waypoint ETAs.
  - Replayed payment webhooks return `200 {"status": "already_processed"}` (idempotent acknowledgement) while blocking duplicate state changes via `payment_events.event_id UNIQUE`.
  - Render Free sleeps when idle (~30–50s cold-start on first wake).

---

## AI Usage Log

AI coding assistance was used to scaffold modules, draft tests, and prepare documentation alongside human architecture decisions, credential/cloud provisioning, debugging, and live verification. See the full [AI_USAGE_LOG.md](AI_USAGE_LOG.md) for the transparent phase-by-phase breakdown.

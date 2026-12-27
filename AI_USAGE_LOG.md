# Tomato Live — AI Usage Log

This log documents how AI coding assistance was used alongside human engineering decisions and verification while building **Tomato Live**.

---

## Summary of Collaboration Model

- **AI Assistant Role:** Drafting boilerplate, scaffolding FastAPI modules and React/TypeScript components, writing Alembic migrations, authoring unit/concurrency tests, drafting documentation/Mermaid diagrams, and running automated verification scripts.
- **Human Role (Vinya Aggarwal):** Problem selection, infrastructure provisioning (GitHub, Docker Desktop, Neon PostgreSQL, Upstash Redis, Groq API key, Render, Vercel), environment & credential management, Git commits/pushes, reviewing phase outputs, directing audit/hardening priorities, and validating live deployments.

---

## Phase-by-Phase Breakdown

| Area | AI-Assisted / AI-Generated Work | Human Decisions, Review & Verification |
| :--- | :--- | :--- |
| **Requirements Analysis & Planning** | Mapped M1–M7, G1–G2, and 3 bonus features into a 6-phase modular monolith + async worker plan. | Confirmed phased execution order and prioritized mandatory requirements before bonus features. |
| **Backend Core & Auth (M1)** | Generated FastAPI app structure, SQLAlchemy 2.0 models, Alembic migrations (`0001`–`0004`), JWT/bcrypt auth, and RBAC dependencies. | Verified role boundaries, disabled public `ADMIN` self-registration in production, and reviewed OpenAPI `/docs`. |
| **Orders, Idempotency & Webhooks (M2, M6)** | Implemented `Idempotency-Key` SHA-256 deduplication, state machine transitions, transactional outbox, and raw-body HMAC-SHA256 webhook verification. | Validated `PAYMENT_WEBHOOK_SECRET=whsec_aiopen_r2_test` and webhook replay behavior. |
| **Redis GEO, Dispatch & Worker (M3, M4)** | Implemented `location_service.py`, `dispatch_service.py`, `dispatch_worker.py` (`XAUTOCLAIM`, `30s` offer expiry, consistent row lock ordering). | Installed Docker Desktop, ran `docker compose up -d --build`, and verified 0 duplicate assignments and 0 capacity violations. |
| **SSE Tracking & AI Support (M5, M7)** | Implemented SSE `/api/orders/{id}/track` over Redis Pub/Sub, Haversine ETA, and Groq tool-calling `support_agent.py` with fallback. | Supplied Groq API key (`openai/gpt-oss-120b`), tested grounded responses, and verified cross-customer `403` isolation. |
| **Frontend Portals & Landing Page** | Built React + Vite + Tailwind + Leaflet + Recharts portals (`/customer/*`, `/restaurant/*`, `/rider/*`, `/admin/*`), `LandingPage.tsx`, and `LoginPage.tsx` demo polish. | Directed landing page design, requested Back to Home button and hackathon demo portal copy polish, and verified Vercel deployment. |
| **Debugging & Hardening** | Diagnosed and fixed SQLite concurrency fixture issues, concurrent cancel-vs-accept race, `Worker` cold-start `UndefinedTableError` via `start.sh` + schema readiness wait, `bcrypt` compatibility warning, and `X-Forwarded-For` rightmost-IP anti-spoofing. | Identified Render Docker command override issue from deployment logs and verified fixes after redeploy. |
| **Testing & Benchmarking** | Authored 34 pytest tests (`test_auth_rbac.py`, `test_orders_payments.py`, `test_dispatch_concurrency.py`, `test_tracking_ai.py`, `test_admin_analytics.py`, `test_stress_and_contracts.py`, `test_security_hardening.py`, `test_rate_limiting.py`, `test_surge_dispatch.py`, `test_route_batching.py`, `test_postgres_redis_integration.py`) and `scripts/simulator.py`. | Executed Docker & cloud benchmarks and confirmed resource limits before running cloud tests. |
| **Cloud Deployment & Docs** | Prepared `.env.render`, `backend/Procfile`, `frontend/vercel.json`, `README.md`, `WALKTHROUGH.md`, `ARCHITECTURE.md`, and `AI_USAGE_LOG.md`. | Provisioned Neon, Upstash, Render, and Vercel services, configured secrets, set `CORS_ORIGINS` and `WORKER_POLL_INTERVAL_SECONDS=5.0`, and reviewed final submission compliance. |

---

## Transparency Note
- Large portions of the initial code, tests, and documentation were drafted with AI assistance and iteratively debugged, tested, and verified against local SQLite/InMemoryRedis, local Docker Compose (PostgreSQL 16 + Redis 7), and the live Render + Neon + Upstash + Vercel deployment.
- **Requires Human Confirmation:** Before final submission, confirm that the GitHub repository creation timestamp (`2026-12-23T13:29:07Z`) and earliest commit (`2026-12-24T15:30:29+05:30`) fall after the official hackathon problem-statement unlock date.

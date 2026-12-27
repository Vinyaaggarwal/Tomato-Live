import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes import admin, auth, eval as eval_routes, orders, payments, restaurants, riders, support, tracking
from app.core.config import get_settings
from app.core.database import Base, dispose_engine, get_db, get_engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.redis_client import close_redis, get_redis
from app.workers.dispatch_worker import (
    ensure_consumer_group,
    run_worker_cycle,
    wait_for_dependencies_and_schema,
)
import app.models  # noqa: F401

logger = logging.getLogger(__name__)


async def _embedded_worker_loop(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    redis = get_redis()
    await wait_for_dependencies_and_schema(redis)
    await ensure_consumer_group(redis)
    poll_interval = max(settings.WORKER_POLL_INTERVAL_SECONDS, 0.05)
    cycle = 0
    consecutive_failures = 0
    logger.info("Embedded dispatch worker started (poll_interval=%.2fs)", poll_interval)
    while not stop_event.is_set():
        cycle += 1
        # Run XAUTOCLAIM every cycle for fast local polling, or every 3rd cycle on high-latency/metered Redis (e.g. Upstash)
        include_reclaim = (poll_interval < 2.0) or (cycle % 3 == 1)
        try:
            await run_worker_cycle(redis, include_reclaim=include_reclaim)
            consecutive_failures = 0
            await asyncio.sleep(poll_interval)
        except Exception:
            consecutive_failures += 1
            backoff = min(poll_interval * (2 ** min(consecutive_failures, 4)), 60.0)
            logger.exception("Error in embedded worker cycle (failure #%d); backing off %.1fs", consecutive_failures, backoff)
            await asyncio.sleep(backoff)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    settings = get_settings()

    if settings.DATABASE_URL.startswith("sqlite"):
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    stop_event = asyncio.Event()
    worker_task: asyncio.Task[None] | None = None
    if settings.RUN_EMBEDDED_WORKER or settings.REDIS_URL.startswith("memory://"):
        worker_task = asyncio.create_task(_embedded_worker_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        await close_redis()
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    @app.get("/", tags=["Health"])
    async def root() -> dict[str, str]:
        return {
            "service": "Tomato Live API",
            "status": "online",
            "description": "Real-time food delivery and intelligent rider dispatch backend",
            "frontend": "https://tomato-live-olive.vercel.app",
            "documentation": "https://tomato-live-4ba6.onrender.com/docs",
            "health": "https://tomato-live-4ba6.onrender.com/health",
            "github": "https://github.com/Vinyaaggarwal/Tomato-Live",
        }

    @app.get("/health", tags=["Health"])
    async def health(db: AsyncSession = Depends(get_db)) -> JSONResponse:
        try:
            await db.execute(text("SELECT 1 FROM outbox_events LIMIT 1"))
            await db.execute(text("SELECT 1 FROM dispatch_jobs LIMIT 1"))
            await db.execute(text("SELECT 1 FROM rider_offers LIMIT 1"))
        except Exception as exc:
            logger.warning("Readiness check failed: %s", exc.__class__.__name__)
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "not_ready",
                    "service": settings.APP_NAME,
                    "detail": "Database schema is not ready (migrations pending)",
                },
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "service": settings.APP_NAME, "schema": "ready"},
        )

    app.include_router(auth.router)
    app.include_router(restaurants.router)
    app.include_router(orders.router)
    app.include_router(payments.router)
    app.include_router(riders.router)
    app.include_router(tracking.router)
    app.include_router(support.router)
    app.include_router(admin.router)
    app.include_router(eval_routes.router)

    return app


app = create_app()

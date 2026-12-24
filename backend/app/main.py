import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin, auth, eval as eval_routes, orders, payments, restaurants, riders, support, tracking
from app.core.config import get_settings
from app.core.database import Base, dispose_engine, get_engine
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.redis_client import close_redis, get_redis
from app.workers.dispatch_worker import ensure_consumer_group, run_worker_cycle
import app.models  # noqa: F401

logger = logging.getLogger(__name__)


async def _embedded_worker_loop(stop_event: asyncio.Event) -> None:
    redis = get_redis()
    await ensure_consumer_group(redis)
    logger.info("Embedded dispatch worker started for local mode")
    while not stop_event.is_set():
        try:
            await run_worker_cycle(redis)
        except Exception:
            logger.exception("Error in embedded worker cycle")
        await asyncio.sleep(0.5)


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

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.APP_NAME}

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

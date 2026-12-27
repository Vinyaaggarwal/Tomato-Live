from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Tomato Live"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    EVAL_MODE: bool = False
    RUN_EMBEDDED_WORKER: bool = False
    WORKER_POLL_INTERVAL_SECONDS: float = 0.2

    # JWT
    JWT_SECRET_KEY: str = "change-me-in-production-super-secret-key"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://tomato:tomato@localhost:5432/tomato_live"
    SYNC_DATABASE_URL: str = "postgresql+psycopg://tomato:tomato@localhost:5432/tomato_live"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Payments
    PAYMENT_WEBHOOK_SECRET: str = "whsec_aiopen_r2_test"
    PAYMENT_WEBHOOK_TOLERANCE_SECONDS: int = 300

    # Dispatch & Tracking
    DISPATCH_RADIUS_KM: float = 5.0
    OFFER_TTL_SECONDS: int = 30
    RIDER_OFFLINE_SECONDS: int = 60
    AVERAGE_RIDER_SPEED_KMH: float = 25.0
    DEFAULT_PREP_TIME_MINUTES: int = 10

    # AI Support
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.groq.com/openai/v1"
    LLM_MODEL: str = "openai/gpt-oss-120b"

    # Rate Limiting (Phase 1 Bonus)
    ENABLE_RATE_LIMITING: bool = True
    RATE_LIMIT_LOGIN_PER_MIN: int = 10
    RATE_LIMIT_REGISTER_PER_MIN: int = 10
    RATE_LIMIT_ORDER_CREATE_PER_MIN: int = 60
    RATE_LIMIT_RIDER_LOCATION_PER_MIN: int = 60
    RATE_LIMIT_OFFER_ACCEPT_PER_MIN: int = 60
    RATE_LIMIT_SUPPORT_ASK_PER_MIN: int = 10

    # Surge-Aware Dispatch (Phase 2 Bonus)
    ENABLE_SURGE_DISPATCH: bool = True
    SURGE_DEMAND_RATIO_THRESHOLD: float = 1.5
    SURGE_MAX_RADIUS_KM: float = 12.0
    SURGE_CACHE_TTL_SECONDS: int = 10
    SURGE_WAIT_WEIGHT_PER_MIN: float = 0.5

    # Two-Order Route Batching (Phase 3 Bonus)
    ENABLE_ROUTE_BATCHING: bool = True
    BATCH_MAX_ORDERS: int = 2
    BATCH_MAX_PICKUP_DISTANCE_KM: float = 2.0
    BATCH_MAX_DETOUR_KM: float = 3.0

    # CORS
    CORS_ORIGINS: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()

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

    # CORS
    CORS_ORIGINS: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()

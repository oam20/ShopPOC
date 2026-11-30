from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables (12-factor config)."""

    model_config = SettingsConfigDict(
        env_file=".env.local",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: str = "local"
    log_level: str = "INFO"
    app_version: str = "0.1.0"
    git_sha: str = "dev"

    # URLs & CORS
    public_web_url: str = "http://localhost:3000"
    public_api_url: str = "http://localhost:8000"
    cors_allowed_origins: str = "http://localhost:3000"

    # Database (PostgreSQL)
    database_url: str = "postgresql+psycopg://shop:shop@localhost:5432/shop"
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth & Security (ADR-005)
    jwt_secret: str = "local-dev-only-change-me-please-32-chars-min"
    jwt_algorithm: str = "HS256"
    access_token_ttl_min: int = 15
    refresh_token_ttl_days: int = 14
    cookie_secure: bool = False
    cookie_domain: str | None = None

    # Business
    reservation_ttl_min: int = 15
    default_currency: str = "INR"

    # Stripe (ADR-004)
    stripe_secret_key: str = "sk_test_replace_me"
    stripe_webhook_secret: str = "whsec_replace_me"
    stripe_publishable_key: str = "pk_test_replace_me"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @field_validator("cookie_domain", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: str | None) -> str | None:
        if value == "":
            return None
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so env vars are parsed once per process."""
    return Settings()

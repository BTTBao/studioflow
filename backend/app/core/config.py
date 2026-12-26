from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Ensure SQLAlchemy uses the synchronous psycopg 3 driver."""
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    return url


class Settings(BaseSettings):
    """Runtime settings for the StudioFlow Phase 0 spike."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "StudioFlow Phase 0 — Rental Concurrency Spike"
    database_url: str = Field(
        default="postgresql+psycopg://studioflow:studioflow_dev@localhost:5432/studioflow_spike",
        alias="DATABASE_URL",
    )
    db_pool_size: int = Field(default=20, ge=1, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=10, ge=0, alias="DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=30, ge=1, alias="DB_POOL_TIMEOUT")
    db_echo: bool = Field(default=False, alias="DB_ECHO")

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_postgres_url(self.database_url)

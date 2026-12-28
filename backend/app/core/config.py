from typing import Literal

from pydantic import Field, SecretStr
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
    """Runtime settings for StudioFlow backend.

    All security secrets must be supplied via environment variables or a secret manager.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "StudioFlow API"
    app_env: Literal["development", "test", "staging", "production"] = Field(
        default="development",
        alias="APP_ENV",
    )
    database_url: str = Field(
        default="postgresql+psycopg://studioflow:studioflow_dev@localhost:5432/studioflow_spike",
        alias="DATABASE_URL",
    )
    db_pool_size: int = Field(default=20, ge=1, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=10, ge=0, alias="DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=30, ge=1, alias="DB_POOL_TIMEOUT")
    db_echo: bool = Field(default=False, alias="DB_ECHO")

    # Authentication & JWT settings (secrets must come from env / secret manager)
    jwt_secret_key: SecretStr | None = Field(default=None, alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_issuer: str = Field(default="studioflow.api", alias="JWT_ISSUER")
    jwt_audience: str = Field(default="studioflow.clients", alias="JWT_AUDIENCE")
    access_token_ttl_seconds: int = Field(
        default=900,
        ge=30,
        le=3600,
        alias="ACCESS_TOKEN_TTL_SECONDS",
    )
    refresh_token_ttl_seconds: int = Field(
        default=1209600,
        ge=60,
        le=2592000,
        alias="REFRESH_TOKEN_TTL_SECONDS",
    )
    # Cookie-based refresh token transport & CSRF settings
    auth_refresh_cookie_name: str = Field(
        default="sf_refresh_token",
        alias="AUTH_REFRESH_COOKIE_NAME",
    )
    auth_csrf_cookie_name: str = Field(
        default="sf_csrf_token",
        alias="AUTH_CSRF_COOKIE_NAME",
    )
    auth_cookie_secure: bool = Field(
        default=False,
        alias="AUTH_COOKIE_SECURE",
    )
    auth_cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax",
        alias="AUTH_COOKIE_SAMESITE",
    )
    auth_cookie_path: str = Field(
        default="/api/v1/auth",
        alias="AUTH_COOKIE_PATH",
    )
    auth_cookie_domain: str | None = Field(
        default=None,
        alias="AUTH_COOKIE_DOMAIN",
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="CORS_ORIGINS",
    )
    trusted_branding_logo_origins: list[str] = Field(
        default_factory=lambda: [
            "https://cdn.studioflow.vn",
            "https://storage.studioflow.vn",
        ],
        alias="TRUSTED_BRANDING_LOGO_ORIGINS",
    )
    # Explicit business-policy gate: order confirmation remains blocked until deposit/confirmation
    # policy is formally approved by stakeholders.
    rental_confirmation_policy_approved: bool = Field(
        default=False,
        alias="RENTAL_CONFIRMATION_POLICY_APPROVED",
    )
    # Test/sandbox-only confirmation gate (NEVER active in staging/production).
    rental_sandbox_confirmation_enabled: bool = Field(
        default=False,
        alias="RENTAL_SANDBOX_CONFIRMATION_ENABLED",
    )
    # Test/sandbox-only manual financial recording & settlement gate
    # (NEVER active in staging/production; real payment gateways are NOT integrated).
    finance_manual_settlement_sandbox_enabled: bool = Field(
        default=False,
        alias="FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED",
    )
    # Require a distinct approver for refund requests (separation of duties).
    finance_require_distinct_refund_approver: bool = Field(
        default=True,
        alias="FINANCE_REQUIRE_DISTINCT_REFUND_APPROVER",
    )
    # Photo Delivery storage & portal security settings (private by default)
    photo_storage_backend: Literal["local", "s3"] = Field(
        default="local",
        alias="PHOTO_STORAGE_BACKEND",
    )
    photo_storage_local_dir: str = Field(
        default=".photo_storage",
        alias="PHOTO_STORAGE_LOCAL_DIR",
    )
    photo_s3_endpoint_url: str | None = Field(
        default=None,
        alias="PHOTO_S3_ENDPOINT_URL",
    )
    photo_s3_bucket: str | None = Field(
        default=None,
        alias="PHOTO_S3_BUCKET",
    )
    photo_s3_region: str = Field(
        default="auto",
        alias="PHOTO_S3_REGION",
    )
    photo_s3_access_key_id: SecretStr | None = Field(
        default=None,
        alias="PHOTO_S3_ACCESS_KEY_ID",
    )
    photo_s3_secret_access_key: SecretStr | None = Field(
        default=None,
        alias="PHOTO_S3_SECRET_ACCESS_KEY",
    )
    photo_s3_addressing_style: Literal["path", "virtual", "auto"] = Field(
        default="path",
        alias="PHOTO_S3_ADDRESSING_STYLE",
    )
    photo_s3_signature_version: str = Field(
        default="s3v4",
        alias="PHOTO_S3_SIGNATURE_VERSION",
    )
    photo_s3_connect_timeout_seconds: float = Field(
        default=5.0,
        ge=0.5,
        le=60.0,
        alias="PHOTO_S3_CONNECT_TIMEOUT_SECONDS",
    )
    photo_s3_read_timeout_seconds: float = Field(
        default=15.0,
        ge=1.0,
        le=120.0,
        alias="PHOTO_S3_READ_TIMEOUT_SECONDS",
    )
    photo_s3_max_attempts: int = Field(
        default=3,
        ge=1,
        le=5,
        alias="PHOTO_S3_MAX_ATTEMPTS",
    )
    photo_s3_multipart_threshold_bytes: int = Field(
        default=5 * 1024 * 1024,
        ge=1024,
        le=100 * 1024 * 1024,
        alias="PHOTO_S3_MULTIPART_THRESHOLD_BYTES",
    )
    photo_presigned_url_ttl_seconds: int = Field(
        default=120,
        ge=30,
        le=300,
        alias="PHOTO_PRESIGNED_URL_TTL_SECONDS",
    )
    photo_portal_download_mode: Literal["proxy", "presigned"] = Field(
        default="proxy",
        alias="PHOTO_PORTAL_DOWNLOAD_MODE",
    )
    photo_max_upload_bytes: int = Field(
        default=15 * 1024 * 1024,
        ge=1024,
        le=50 * 1024 * 1024,
        alias="PHOTO_MAX_UPLOAD_BYTES",
    )
    photo_max_image_pixels: int = Field(
        default=25_000_000,
        ge=10_000,
        le=100_000_000,
        alias="PHOTO_MAX_IMAGE_PIXELS",
    )
    photo_portal_session_ttl_seconds: int = Field(
        default=900,
        ge=60,
        le=3600,
        alias="PHOTO_PORTAL_SESSION_TTL_SECONDS",
    )
    photo_portal_cookie_name: str = Field(
        default="sf_portal_session",
        alias="PHOTO_PORTAL_COOKIE_NAME",
    )
    photo_portal_rate_limit_per_minute: int = Field(
        default=120,
        ge=1,
        le=10_000,
        alias="PHOTO_PORTAL_RATE_LIMIT_PER_MINUTE",
    )
    # Bounded gallery ZIP export limits
    photo_zip_max_files: int = Field(
        default=50,
        ge=1,
        le=500,
        alias="PHOTO_ZIP_MAX_FILES",
    )
    photo_zip_max_source_bytes: int = Field(
        default=100 * 1024 * 1024,
        ge=1024,
        le=1024 * 1024 * 1024,
        alias="PHOTO_ZIP_MAX_SOURCE_BYTES",
    )
    photo_zip_max_archive_bytes: int = Field(
        default=100 * 1024 * 1024,
        ge=1024,
        le=1024 * 1024 * 1024,
        alias="PHOTO_ZIP_MAX_ARCHIVE_BYTES",
    )
    photo_zip_max_duration_seconds: float = Field(
        default=30.0,
        ge=1.0,
        le=300.0,
        alias="PHOTO_ZIP_MAX_DURATION_SECONDS",
    )
    photo_zip_max_concurrent_jobs: int = Field(
        default=4,
        ge=1,
        le=32,
        alias="PHOTO_ZIP_MAX_CONCURRENT_JOBS",
    )
    photo_zip_lease_ttl_seconds: int = Field(
        default=60,
        ge=5,
        le=600,
        alias="PHOTO_ZIP_LEASE_TTL_SECONDS",
    )
    photo_reconcile_grace_period_seconds: int = Field(
        default=86400,
        ge=0,
        le=31_536_000,
        alias="PHOTO_RECONCILE_GRACE_PERIOD_SECONDS",
    )
    # Distributed Redis coordination (multi-worker rate limiting & ZIP export leases)
    redis_enabled: bool = Field(
        default=False,
        alias="REDIS_ENABLED",
    )
    redis_url: SecretStr | None = Field(
        default=None,
        alias="REDIS_URL",
    )
    redis_key_prefix: str = Field(
        default="studioflow",
        alias="REDIS_KEY_PREFIX",
    )
    redis_connect_timeout_seconds: float = Field(
        default=2.0,
        ge=0.2,
        le=30.0,
        alias="REDIS_CONNECT_TIMEOUT_SECONDS",
    )
    redis_operation_timeout_seconds: float = Field(
        default=2.0,
        ge=0.2,
        le=30.0,
        alias="REDIS_OPERATION_TIMEOUT_SECONDS",
    )
    redis_tls_enabled: bool = Field(
        default=False,
        alias="REDIS_TLS_ENABLED",
    )
    # Optional bearer token to restrict /metrics scraping in staging/production
    metrics_bearer_token: SecretStr | None = Field(
        default=None,
        alias="METRICS_BEARER_TOKEN",
    )
    # Standalone notification outbox & reminder worker configuration
    notification_worker_poll_interval_seconds: float = Field(
        default=5.0,
        ge=0.2,
        le=300.0,
        alias="NOTIFICATION_WORKER_POLL_INTERVAL_SECONDS",
    )
    notification_reminder_scan_interval_seconds: float = Field(
        default=300.0,
        ge=5.0,
        le=86400.0,
        alias="NOTIFICATION_REMINDER_SCAN_INTERVAL_SECONDS",
    )
    notification_worker_batch_size: int = Field(
        default=20,
        ge=1,
        le=100,
        alias="NOTIFICATION_WORKER_BATCH_SIZE",
    )
    notification_worker_lease_seconds: int = Field(
        default=30,
        ge=5,
        le=600,
        alias="NOTIFICATION_WORKER_LEASE_SECONDS",
    )
    notification_expiring_link_horizon_hours: int = Field(
        default=48,
        ge=1,
        le=168,
        alias="NOTIFICATION_EXPIRING_LINK_HORIZON_HOURS",
    )

    # Public studio website rate limit (unauthenticated read-only endpoints)
    public_site_rate_limit_per_minute: int = Field(
        default=120,
        ge=10,
        le=5000,
        alias="PUBLIC_SITE_RATE_LIMIT_PER_MINUTE",
    )
    # Public booking inquiry submission rate limit (unauthenticated POST endpoint)
    public_inquiry_rate_limit_per_minute: int = Field(
        default=20,
        ge=3,
        le=1000,
        alias="PUBLIC_INQUIRY_RATE_LIMIT_PER_MINUTE",
    )
    # Customer Journey Portal session cookie, TTL & rate limiting (isolated from album portal)
    customer_journey_cookie_name: str = Field(
        default="sf_journey_session",
        alias="CUSTOMER_JOURNEY_COOKIE_NAME",
    )
    customer_journey_session_ttl_seconds: int = Field(
        default=900,
        ge=60,
        le=3600,
        alias="CUSTOMER_JOURNEY_SESSION_TTL_SECONDS",
    )
    customer_journey_rate_limit_per_minute: int = Field(
        default=60,
        ge=1,
        le=10_000,
        alias="CUSTOMER_JOURNEY_RATE_LIMIT_PER_MINUTE",
    )

    @property
    def is_sandbox_confirmation_allowed(self) -> bool:
        """Fail-closed guard: sandbox confirmation is ONLY permitted in development/test."""
        return (
            self.rental_sandbox_confirmation_enabled
            and self.app_env in ("development", "test")
        )

    @property
    def is_finance_sandbox_allowed(self) -> bool:
        """Fail-closed guard: manual financial recording/settlement runs ONLY in dev/test."""
        return (
            self.finance_manual_settlement_sandbox_enabled
            and self.app_env in ("development", "test")
        )

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_postgres_url(self.database_url)

    def require_jwt_secret(self) -> str:
        """Return configured JWT signing secret or fail closed if unset/weak."""
        if self.jwt_secret_key is None:
            raise RuntimeError("JWT_SECRET_KEY environment variable is not configured.")
        secret = self.jwt_secret_key.get_secret_value()
        if len(secret.encode("utf-8")) < 32:
            raise RuntimeError("JWT_SECRET_KEY must be at least 32 bytes long.")
        return secret

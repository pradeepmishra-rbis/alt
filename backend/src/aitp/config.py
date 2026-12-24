"""Settings. Every value can be overridden by an AITP_ environment variable."""

from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AITP_", env_file=".env", extra="ignore")

    environment: str = "local"
    demo_mode: bool = True

    owner_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/aitp"
    app_database_url: str = "postgresql+psycopg://aitp_app:aitp_app@localhost:5432/aitp"
    ledger_database_url: str = "postgresql+psycopg://aitp_ledger:aitp_ledger@localhost:5432/aitp"
    redis_url: str = "redis://localhost:6379/0"
    kafka_bootstrap: str = "localhost:19092"

    oidc_issuer: str = "http://localhost:8090"
    oidc_jwks_url: str = "http://localhost:8090/jwks"
    oidc_audience: str = "aitp"
    step_up_max_age_seconds: int = 300

    sponsor_url: str = "http://localhost:8092"
    sponsor_client_id: str = "aitp-platform"
    sponsor_client_secret: str = "local-demo-only"  # noqa: S105
    api_public_url: str = "http://localhost:8000"
    mcp_url: str = "http://localhost:8091/mcp"
    mcp_resource: str = "aitp"
    inbound_dir: str = "var/sftp/inbound"

    rate_limit_per_minute: int = 600
    max_upload_bytes: int = 5_000_000

    # Demonstration defaults, not policy.
    tier2_threshold: Decimal = Decimal("250000")
    tier3_threshold: Decimal = Decimal("1000000")
    funding_window_business_days: int = 5
    settlement_timeout_business_days: int = 3
    approval_escalation_business_days: int = 2
    draft_expiry_days: int = 30
    reconciliation_tolerance: Decimal = Decimal("0.01")
    statement_grace_hours: int = 24
    eligibility_valid_days: int = 30
    consumer_max_attempts: int = 5
    consumer_backoff_seconds: float = 0.2
    reconcile_every_seconds: int = 20

    # Empty means the offline deterministic model. Example: "anthropic:claude-opus-5-6".
    llm_model: str = ""

    otel_endpoint: str = ""
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()

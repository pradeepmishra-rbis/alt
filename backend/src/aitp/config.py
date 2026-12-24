"""Settings. Every value can be overridden by an AITP_ environment variable."""

from decimal import Decimal
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_SECRET = "local-demo-only"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AITP_", env_file=".env", extra="ignore")

    environment: str = "local"
    demo_mode: bool = True

    owner_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/aitp"
    app_database_url: str = "postgresql+psycopg://aitp_app:aitp_app@localhost:5432/aitp"
    ledger_database_url: str = "postgresql+psycopg://aitp_ledger:aitp_ledger@localhost:5432/aitp"
    redis_url: str = "redis://localhost:6379/0"
    kafka_bootstrap: str = "localhost:19092"
    kafka_replication: int = 1
    kafka_username: str = ""
    kafka_password: str = ""

    oidc_issuer: str = "http://localhost:8090"
    oidc_jwks_url: str = "http://localhost:8090/jwks"
    oidc_audience: str = "aitp"
    step_up_max_age_seconds: int = 300

    sponsor_url: str = "http://localhost:8092"
    sponsor_client_id: str = "aitp-platform"
    sponsor_client_secret: str = LOCAL_SECRET
    partner_client_secret: str = LOCAL_SECRET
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

    # Empty means the offline deterministic model. Example: "anthropic:claude-sonnet-5-6".
    llm_model: str = ""
    llm_effort: str = "medium"
    llm_price: str = ""  # dollars per million tokens: input,cache write,cache read,output
    llm_run_limit_usd: Decimal = Decimal("0.50")  # one investigation
    llm_run_limit_seconds: int = 90  # no new model call after this
    llm_daily_limit_usd: Decimal = Decimal("5")  # everyone together, by UTC day

    otel_endpoint: str = ""
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _production_is_strict(self) -> "Settings":
        """Refuse to start in production with demonstration sign-in, local secrets or unencrypted links."""
        if self.environment != "production":
            return self
        problems = []
        if self.demo_mode:
            problems.append("AITP_DEMO_MODE must be false")
        if LOCAL_SECRET in (self.sponsor_client_secret, self.partner_client_secret):
            problems.append("client secrets must be set")
        if any("aitp_app:aitp_app@" in u or "aitp_ledger:aitp_ledger@" in u for u in self.database_urls):
            problems.append("database passwords must be set")
        if any(not u.startswith("https://") for u in (self.oidc_issuer, self.oidc_jwks_url)):
            problems.append("the identity provider must use https")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def database_urls(self) -> tuple[str, str, str]:
        return self.owner_database_url, self.app_database_url, self.ledger_database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()

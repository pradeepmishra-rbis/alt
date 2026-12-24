"""Production start-up rules and connection options."""

import pytest
from pydantic import ValidationError

from aitp.config import Settings
from aitp.platform import kafka


def test_production_refuses_demonstration_settings():
    with pytest.raises(ValidationError) as caught:
        Settings(environment="production")
    message = str(caught.value)
    for part in ("AITP_DEMO_MODE", "client secrets", "database passwords", "https"):
        assert part in message


def test_production_starts_when_everything_is_set():
    Settings(
        environment="production",
        demo_mode=False,
        sponsor_client_secret="a",
        partner_client_secret="b",
        app_database_url="postgresql+psycopg://aitp_app:x@db/aitp",
        ledger_database_url="postgresql+psycopg://aitp_ledger:y@db/aitp",
        oidc_issuer="https://id.example",
        oidc_jwks_url="https://id.example/jwks",
    )


def test_kafka_uses_tls_when_a_user_is_set(monkeypatch):
    monkeypatch.setattr(kafka, "get_settings", lambda: Settings(kafka_username="aitp", kafka_password="p"))
    assert kafka.connection()["security.protocol"] == "SASL_SSL"
    monkeypatch.setattr(kafka, "get_settings", lambda: Settings(kafka_username=""))
    assert "security.protocol" not in kafka.connection()

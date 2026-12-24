"""Outbound port to fund sponsors, with an HTTP adapter for the simulator."""

import uuid
from decimal import Decimal
from typing import Protocol

import httpx
from pydantic import BaseModel

from aitp.config import get_settings


class SponsorOrder(BaseModel):
    instruction_id: uuid.UUID
    transaction_id: uuid.UUID
    fund_code: str
    investor_account: str
    amount: Decimal
    commitment: Decimal


class SponsorGateway(Protocol):
    def submit(self, order: SponsorOrder) -> None: ...

    def statement(self) -> list[dict]: ...


class HttpSponsor:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = httpx.Client(base_url=self.settings.sponsor_url, timeout=5)

    def _headers(self) -> dict[str, str]:
        token = self.client.post(
            "/oauth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.settings.sponsor_client_id,
                "client_secret": self.settings.sponsor_client_secret,
            },
        )
        token.raise_for_status()
        return {"authorization": f"Bearer {token.json()['access_token']}"}

    def submit(self, order: SponsorOrder) -> None:
        response = self.client.post(
            "/v1/subscriptions",
            json=order.model_dump(mode="json"),
            headers={**self._headers(), "idempotency-key": str(order.instruction_id)},
        )
        response.raise_for_status()

    def statement(self) -> list[dict]:
        response = self.client.get("/v1/statement", headers=self._headers())
        response.raise_for_status()
        return response.json()["records"]


_sponsor: SponsorGateway | None = None


def get_sponsor() -> SponsorGateway:
    global _sponsor
    if _sponsor is None:
        _sponsor = HttpSponsor()
    return _sponsor


def use_sponsor(sponsor: SponsorGateway | None) -> None:
    global _sponsor
    _sponsor = sponsor

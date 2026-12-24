"""Simulated outside parties: a fund sponsor that answers subscriptions, and its bank statement.

It runs as its own process, holds its own records and shares no database with the platform.
Behaviour for one transaction can be set in advance to show failures on demand.
"""

import hmac
import logging
import os
import secrets
import threading
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, Form, Header, HTTPException
from pydantic import BaseModel

from aitp.config import get_settings
from aitp.partner.sponsor import SponsorOrder

log = logging.getLogger("sponsor")
Mode = Literal["confirm", "reject", "partial", "duplicate", "mismatch", "silent"]
CLIENT_ID = os.environ.get("SPONSOR_CLIENT_ID", "aitp-platform")
CLIENT_SECRET = get_settings().sponsor_client_secret
PLATFORM = os.environ.get("SPONSOR_PLATFORM_URL", "http://localhost:8000")
IDENTITY = os.environ.get("SPONSOR_IDENTITY_URL", "http://localhost:8090")
DELAY = float(os.environ.get("SPONSOR_DELAY_SECONDS", "1.5"))


class Behaviour(BaseModel):
    transaction_id: str
    mode: Mode


class SponsorBook:
    """The sponsor's own records and its decision for each order."""

    def __init__(self) -> None:
        self.orders: dict[str, SponsorOrder] = {}
        self.modes: dict[str, Mode] = {}
        self.records: list[dict] = []

    def accept(self, order: SponsorOrder) -> tuple[dict | None, int]:
        """Return the reply and how many times to send it. A repeated order gets the same reply."""
        key = str(order.instruction_id)
        repeat = key in self.orders
        if repeat and self.orders[key] != order:
            raise ValueError("instruction ID reused with different content")
        self.orders[key] = order
        mode = self.modes.get(str(order.transaction_id), "confirm")
        if mode == "silent":
            return None, 0
        reference = f"SPN-{key[:8].upper()}"
        if mode == "reject":
            return {
                "instruction_id": key,
                "status": "REJECTED",
                "sponsor_reference": reference,
                "reason": "Investor cap reached for this closing",
            }, 1
        amount = (order.amount * Decimal("0.8")).quantize(Decimal("0.01")) if mode == "partial" else order.amount
        if not repeat:
            reported = amount - Decimal("250") if mode == "mismatch" else amount
            self._record("SPONSOR", reference, order, reported)
            self._record("BANK", f"BNK-{key[:8].upper()}", order, amount)
        reply = {"instruction_id": key, "status": "CONFIRMED", "amount": str(amount), "sponsor_reference": reference}
        return reply, 2 if mode == "duplicate" else 1

    def _record(self, source: str, external_id: str, order: SponsorOrder, amount: Decimal) -> None:
        self.records.append(
            {
                "source": source,
                "external_id": external_id,
                "transaction_ref": str(order.transaction_id),
                "fund_code": order.fund_code,
                "amount": str(amount),
                "value_date": datetime.now(UTC).date().isoformat(),
            }
        )


book = SponsorBook()
tokens: dict[str, float] = {}
lock = threading.Lock()
app = FastAPI(title="Simulated fund sponsor", version="1.0", description="Synthetic. Not a real institution.")


@app.post("/oauth/token")
def token(
    grant_type: Annotated[str, Form()], client_id: Annotated[str, Form()], client_secret: Annotated[str, Form()]
) -> dict:
    known = hmac.compare_digest(client_id, CLIENT_ID) and hmac.compare_digest(client_secret, CLIENT_SECRET)
    if grant_type != "client_credentials" or not known:
        raise HTTPException(401, "invalid_client")
    now = time.time()
    for old in [k for k, expiry in tokens.items() if expiry < now]:
        tokens.pop(old, None)
    value = secrets.token_urlsafe(24)
    tokens[value] = now + 300
    return {"access_token": value, "token_type": "Bearer", "expires_in": 300}


def authorized(authorization: Annotated[str, Header()] = "") -> None:
    if tokens.get(authorization.removeprefix("Bearer "), 0) < time.time():
        raise HTTPException(401, "invalid_token")


@app.post("/v1/subscriptions", status_code=202, dependencies=[Depends(authorized)])
def subscribe(order: SponsorOrder, idempotency_key: Annotated[str, Header()]) -> dict:
    if idempotency_key != str(order.instruction_id):
        raise HTTPException(400, "idempotency key must be the instruction ID")
    with lock:
        try:
            reply, times = book.accept(order)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
    if reply:
        threading.Thread(target=answer, args=(reply, times), daemon=True).start()
    return {"status": "RECEIVED"}


@app.get("/v1/statement", dependencies=[Depends(authorized)])
def statement() -> dict:
    return {"records": book.records}


@app.post("/simulation/behaviour", dependencies=[Depends(authorized)])
def behave(choice: Behaviour) -> dict:
    book.modes[choice.transaction_id] = choice.mode
    return {"transaction_id": choice.transaction_id, "mode": choice.mode}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


def answer(reply: dict, times: int) -> None:
    time.sleep(DELAY)
    for _ in range(times):
        for attempt in range(8):
            try:
                access = (
                    httpx.post(
                        f"{IDENTITY}/token",
                        timeout=5,
                        data={
                            "grant_type": "client_credentials",
                            "client_id": "sponsor-simulator",
                            "client_secret": get_settings().partner_client_secret,
                        },
                    )
                    .raise_for_status()
                    .json()["access_token"]
                )
                httpx.post(
                    f"{PLATFORM}/api/v1/partner/settlement-replies",
                    json=reply,
                    timeout=5,
                    headers={"authorization": f"Bearer {access}"},
                ).raise_for_status()
                break
            except httpx.HTTPError as error:
                log.warning("callback attempt %s failed: %s", attempt + 1, error)
                time.sleep(min(30, 2**attempt))

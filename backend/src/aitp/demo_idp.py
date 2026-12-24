"""Demonstration identity provider. NOT for production.

It speaks standard OIDC metadata, JWKS and RS256 tokens, so the platform verifies tokens exactly as it
would from a real provider. What is simulated: signing in is choosing a persona, and the one-time code
comes from an on-screen authenticator. Point AITP_OIDC_* at a real provider to replace it.
"""

import base64
import hashlib
import hmac
import struct
import time
import uuid
from typing import Annotated

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from pydantic import BaseModel

from aitp.config import get_settings

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = uuid.uuid4().hex[:12]
TOKEN_SECONDS = 1800


class Persona(BaseModel):
    id: str
    name: str
    title: str
    roles: list[str]
    investor_id: str | None = None


ELEANOR, RAVI = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
PERSONAS = {
    p.id: p
    for p in (
        Persona(id="eleanor", name="Eleanor Whitfield", title="Investor", roles=["investor"], investor_id=ELEANOR),
        Persona(id="ravi", name="Ravi Menon", title="Investor", roles=["investor"], investor_id=RAVI),
        Persona(id="priya", name="Priya Nair", title="Operations Analyst", roles=["operations_analyst"]),
        Persona(id="marcus", name="Marcus Bell", title="Operations Manager", roles=["operations_manager"]),
        Persona(id="helena", name="Helena Ortiz", title="Compliance Officer", roles=["compliance_officer"]),
        Persona(id="tomas", name="Tomas Lind", title="Settlement Officer", roles=["settlement_officer"]),
        Persona(id="grace", name="Grace Okafor", title="Finance Controller", roles=["finance_controller"]),
        Persona(id="owen", name="Owen Park", title="Auditor", roles=["auditor"]),
        Persona(id="sam", name="Sam Reyes", title="System Administrator", roles=["system_administrator"]),
    )
}
CLIENTS = {"sponsor-simulator": (get_settings().partner_client_secret, ["partner"])}

app = FastAPI(title="Demonstration identity provider", version="1.0")


def _secret(user: str) -> bytes:
    return hashlib.sha256(f"simulated-authenticator:{user}".encode()).digest()[:20]


def one_time_code(user: str, at: float | None = None) -> str:
    """RFC 6238 time-based code."""
    counter = int((at or time.time()) // 30)
    digest = hmac.new(_secret(user), struct.pack(">Q", counter), hashlib.sha1).digest()
    start = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[start : start + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def issue(subject: str, name: str, roles: list[str], investor_id: str | None = None, otp: bool = False) -> str:
    settings, now = get_settings(), int(time.time())
    claims = {
        "iss": settings.oidc_issuer,
        "aud": settings.oidc_audience,
        "sub": subject,
        "name": name,
        "roles": roles,
        "iat": now,
        "exp": now + TOKEN_SECONDS,
        "auth_time": now,
        "jti": uuid.uuid4().hex,
        "amr": ["pwd", "otp"] if otp else ["pwd"],
    }
    if investor_id:
        claims["investor_id"] = investor_id
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": KID})


@app.get("/.well-known/openid-configuration")
def metadata() -> dict:
    issuer = get_settings().oidc_issuer
    return {
        "issuer": issuer,
        "jwks_uri": f"{issuer}/jwks",
        "token_endpoint": f"{issuer}/token",
        "grant_types_supported": ["client_credentials", "urn:aitp:demo-persona"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "subject_types_supported": ["public"],
        "response_types_supported": [],
    }


@app.get("/jwks")
def jwks() -> dict:
    def number(value: int) -> str:
        return base64.urlsafe_b64encode(value.to_bytes((value.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()

    public = KEY.public_key().public_numbers()
    return {
        "keys": [{"kty": "RSA", "use": "sig", "alg": "RS256", "kid": KID, "n": number(public.n), "e": number(public.e)}]
    }


@app.get("/personas")
def personas() -> list[Persona]:
    return list(PERSONAS.values())


@app.get("/simulated-authenticator/{user}")
def authenticator(user: str) -> dict:
    if user not in PERSONAS:
        raise HTTPException(404)
    return {"code": one_time_code(user), "note": "Simulated. A real code would appear on the person's own device."}


@app.post("/token")
def token(
    grant_type: Annotated[str, Form()],
    persona: Annotated[str, Form()] = "",
    code: Annotated[str, Form()] = "",
    client_id: Annotated[str, Form()] = "",
    client_secret: Annotated[str, Form()] = "",
) -> dict:
    if grant_type == "client_credentials":
        known = CLIENTS.get(client_id)
        if not known or not hmac.compare_digest(known[0], client_secret):
            raise HTTPException(401, "invalid_client")
        value = issue(client_id, client_id, known[1])
    elif grant_type == "urn:aitp:demo-persona":
        who = PERSONAS.get(persona)
        if who is None:
            raise HTTPException(400, "invalid_grant")
        if code and code not in (one_time_code(who.id), one_time_code(who.id, time.time() - 30)):
            raise HTTPException(400, "invalid_code")
        value = issue(who.id, who.name, who.roles, who.investor_id, otp=bool(code))
    else:
        raise HTTPException(400, "unsupported_grant_type")
    return {"access_token": value, "token_type": "Bearer", "expires_in": TOKEN_SECONDS}


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}

"""Who is calling and what they may do. Tokens are checked here, in every service that accepts one."""

import enum
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Request

from aitp.config import get_settings
from aitp.platform.errors import DomainError, Forbidden


class Role(enum.StrEnum):
    INVESTOR = "investor"
    OPS_ANALYST = "operations_analyst"
    OPS_MANAGER = "operations_manager"
    COMPLIANCE = "compliance_officer"
    SETTLEMENT = "settlement_officer"
    CONTROLLER = "finance_controller"
    AUDITOR = "auditor"
    ADMIN = "system_administrator"
    PARTNER = "partner"


OPERATIONS = {Role.OPS_ANALYST, Role.OPS_MANAGER}
STAFF = OPERATIONS | {Role.COMPLIANCE, Role.SETTLEMENT, Role.CONTROLLER, Role.AUDITOR}


class Unauthorized(DomainError):
    status = 401
    code = "unauthorized"


@dataclass(frozen=True)
class Principal:
    subject: str
    name: str
    roles: frozenset[Role]
    investor_id: str | None = None
    strong_auth_at: int | None = None
    token: str = field(default="", repr=False)

    @property
    def is_investor(self) -> bool:
        return Role.INVESTOR in self.roles

    @property
    def role(self) -> str:
        return ",".join(sorted(self.roles))

    def has(self, *roles: Role) -> bool:
        return bool(self.roles & set(roles))

    def require(self, *roles: Role) -> None:
        if not self.has(*roles):
            raise Forbidden("Your role does not allow this action", needed=sorted(roles))

    def may_see_investor(self, investor_id: object) -> bool:
        return self.investor_id == str(investor_id) if self.is_investor else self.has(*STAFF)

    def require_recent_code(self) -> None:
        age = time.time() - (self.strong_auth_at or 0)
        if age > get_settings().step_up_max_age_seconds:
            raise Forbidden("Confirm this action with a one-time code", code="step_up_required")


SYSTEM = Principal("system", "Workflow engine", frozenset())


@lru_cache
def _jwks(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=300)


def verify_token(token: str) -> Principal:
    settings = get_settings()
    try:
        key = _jwks(settings.oidc_jwks_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as error:
        raise Unauthorized("The access token is not valid") from error
    roles = frozenset(Role(r) for r in claims.get("roles", []) if r in Role._value2member_map_)
    if Role.INVESTOR in roles and (not claims.get("investor_id") or len(roles) > 1):
        raise Unauthorized("Investor tokens must carry one investor and no staff role")
    return Principal(
        subject=claims["sub"],
        name=claims.get("name", claims["sub"]),
        roles=roles,
        investor_id=claims.get("investor_id"),
        strong_auth_at=claims.get("auth_time") if "otp" in claims.get("amr", []) else None,
        token=token,
    )


def current_principal(request: Request) -> Principal:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthorized("Sign in to continue")
    principal = verify_token(token)
    request.state.principal = principal
    return principal


CurrentUser = Annotated[Principal, Depends(current_principal)]


def allow(*roles: Role) -> Callable[[Principal], Principal]:
    def check(principal: CurrentUser) -> Principal:
        principal.require(*roles)
        return principal

    return check


def mask(value: str | None, keep: int = 4) -> str | None:
    if not value:
        return value
    return "•" * max(0, len(value) - keep) + value[-keep:]


def mask_email(value: str) -> str:
    name, _, domain = value.partition("@")
    return f"{name[:1]}•••@{domain}"

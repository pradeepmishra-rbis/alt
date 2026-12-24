"""Published interface of Investor Management."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aitp.contexts.investor.models import Investor, InvestorAccount
from aitp.platform import audit, clock
from aitp.platform.errors import NotFound
from aitp.platform.events import InvestorCreated, emit
from aitp.platform.security import Principal, mask, mask_email


class InvestorProfile(BaseModel):
    id: uuid.UUID
    legal_name: str
    kind: str
    email: str
    tax_id: str
    country: str
    risk_class: str
    annual_income: Decimal
    net_worth: Decimal
    investable_assets: Decimal
    accredited: bool
    accreditation_expires: date | None
    qualified_purchaser: bool
    kyc_status: str
    documents_on_file: list[str]
    accounts: list[dict]


class NewInvestor(BaseModel):
    legal_name: str = Field(min_length=2, max_length=120)
    kind: Literal["INDIVIDUAL", "ENTITY"] = "INDIVIDUAL"
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    tax_id: str = Field(min_length=4, max_length=20)
    country: str = Field(default="US", pattern="^[A-Z]{2}$")
    risk_class: Literal["CONSERVATIVE", "MODERATE", "AGGRESSIVE"] = "MODERATE"
    annual_income: Decimal = Field(ge=0)
    net_worth: Decimal = Field(ge=0)
    investable_assets: Decimal = Field(ge=0)
    accredited: bool = False
    accreditation_expires: date | None = None
    qualified_purchaser: bool = False
    documents_on_file: list[str] = []


def create(
    session: Session,
    data: NewInvestor,
    actor: Principal,
    kyc_status: str = "PENDING",
    investor_id: uuid.UUID | None = None,
) -> InvestorProfile:
    investor = Investor(
        id=investor_id or uuid.uuid4(), **data.model_dump(), kyc_status=kyc_status, created_at=clock.now()
    )
    session.add(investor)
    session.flush()
    session.execute(select(func.pg_advisory_xact_lock(4711)))  # one account number at a time
    number = f"AI-{10000 + (session.scalar(select(func.count()).select_from(InvestorAccount)) or 0) + 1}"
    session.add(
        InvestorAccount(
            number=number,
            investor_id=investor.id,
            name=f"{data.legal_name} alternatives",
            status="ACTIVE",
            created_at=clock.now(),
        )
    )
    audit.record(session, f"investor:{investor.id}", actor.subject, actor.role, "investor.created", account=number)
    emit(session, "InvestorCreated", InvestorCreated(investor_id=investor.id), aggregate_id=investor.id)
    session.flush()
    return get(session, investor.id)


def set_kyc(session: Session, investor_id: uuid.UUID, status: str, actor: Principal) -> InvestorProfile:
    investor = session.get(Investor, investor_id, with_for_update=True)
    if investor is None:
        raise NotFound("No such investor")
    audit.record(
        session,
        f"investor:{investor.id}",
        actor.subject,
        actor.role,
        "investor.kyc_simulated",
        before=investor.kyc_status,
        after=status,
    )
    investor.kyc_status = status
    session.flush()
    return get(session, investor_id)


def add_document_on_file(session: Session, investor_id: uuid.UUID, kind: str) -> None:
    investor = session.get(Investor, investor_id, with_for_update=True)
    if investor and kind not in investor.documents_on_file:
        investor.documents_on_file = [*investor.documents_on_file, kind]


def _profile(session: Session, investor: Investor) -> InvestorProfile:
    accounts = session.scalars(select(InvestorAccount).where(InvestorAccount.investor_id == investor.id))
    return InvestorProfile(
        **{k: getattr(investor, k) for k in InvestorProfile.model_fields if k != "accounts"},
        accounts=[{"number": a.number, "name": a.name, "status": a.status} for a in accounts],
    )


def get(session: Session, investor_id: uuid.UUID) -> InvestorProfile:
    investor = session.get(Investor, investor_id)
    if investor is None:
        raise NotFound("No such investor")
    return _profile(session, investor)


def masked(profile: InvestorProfile) -> InvestorProfile:
    return profile.model_copy(update={"tax_id": mask(profile.tax_id), "email": mask_email(profile.email)})


def list_all(session: Session) -> list[InvestorProfile]:
    return [_profile(session, i) for i in session.scalars(select(Investor).order_by(Investor.legal_name))]


def names(session: Session) -> dict[uuid.UUID, str]:
    return {i: n for i, n in session.execute(select(Investor.id, Investor.legal_name))}

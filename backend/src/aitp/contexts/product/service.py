"""Published interface of Investment Product Management."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.contexts.product.models import Fund, NavPoint, Sponsor
from aitp.platform import clock
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.events import InvestmentProductCreated, emit


class FundView(BaseModel):
    code: str
    name: str
    asset_class: str
    sponsor_code: str
    sponsor_name: str
    currency: str
    minimum_investment: Decimal
    initial_call_pct: Decimal
    requires_qualified_purchaser: bool
    risk_level: str
    status: str
    window_opens: date
    window_closes: date
    window_open: bool
    liquidity: str
    lockup_months: int
    units_outstanding: Decimal
    summary: str
    nav_per_unit: Decimal
    nav_date: date
    nav_history: list[dict]


def _view(session: Session, fund: Fund) -> FundView:
    points = list(
        session.scalars(select(NavPoint).where(NavPoint.fund_code == fund.code).order_by(NavPoint.valuation_date))
    )
    sponsor = session.get_one(Sponsor, fund.sponsor_code)
    own = {k: getattr(fund, k) for k in FundView.model_fields if hasattr(fund, k)}
    return FundView(
        **own,
        sponsor_name=sponsor.name,
        window_open=fund.status == "OPEN" and fund.window_opens <= clock.today() <= fund.window_closes,
        nav_per_unit=points[-1].nav_per_unit,
        nav_date=points[-1].valuation_date,
        nav_history=[{"date": p.valuation_date, "nav": p.nav_per_unit} for p in points],
    )


def get(session: Session, code: str) -> FundView:
    fund = session.get(Fund, code)
    if fund is None:
        raise NotFound("No such fund")
    return _view(session, fund)


def list_all(session: Session) -> list[FundView]:
    return [_view(session, f) for f in session.scalars(select(Fund).order_by(Fund.name))]


def create(session: Session, sponsor_name: str, first_nav: Decimal, nav_date: date, **fields) -> FundView:
    if session.get(Sponsor, fields["sponsor_code"]) is None:
        session.add(Sponsor(code=fields["sponsor_code"], name=sponsor_name))
        session.flush()
    fund = Fund(**fields)
    session.add(fund)
    session.flush()
    emit(session, "InvestmentProductCreated", InvestmentProductCreated(fund_code=fund.code), aggregate_id=fund.code)
    publish_nav(session, fund.code, first_nav, nav_date)
    return _view(session, fund)


def publish_nav(session: Session, code: str, nav: Decimal, valuation_date: date) -> None:
    if nav <= 0:
        raise DomainError("NAV per unit must be above zero")
    if session.get(Fund, code) is None:
        raise NotFound("No such fund")
    exists = session.scalar(
        select(NavPoint).where(NavPoint.fund_code == code, NavPoint.valuation_date == valuation_date)
    )
    if exists:
        raise DomainError("A NAV is already published for that date", code="nav_exists")
    session.add(NavPoint(fund_code=code, valuation_date=valuation_date, nav_per_unit=nav, published_at=clock.now()))
    session.flush()

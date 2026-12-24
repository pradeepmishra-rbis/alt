"""Two database roles. The app role cannot write journals; the ledger role cannot change workflow tables."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import DateTime, Numeric, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from aitp.config import get_settings


class Base(DeclarativeBase):
    type_annotation_map = {
        Decimal: Numeric(20, 4),
        datetime: DateTime(timezone=True),
    }


def new_id() -> uuid.UUID:
    return uuid.uuid4()


@lru_cache
def _factory(role: str) -> sessionmaker[Session]:
    settings = get_settings()
    url = settings.ledger_database_url if role == "ledger" else settings.app_database_url
    engine = create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20)
    return sessionmaker(engine, expire_on_commit=False)


def reset_engines() -> None:
    _factory.cache_clear()


@contextmanager
def session_scope(role: str = "app", investor_id: str | None = None) -> Iterator[Session]:
    """One transaction. With investor_id set, row-level security limits every read to that investor."""
    with _factory(role)() as session, session.begin():
        if role == "app":
            session.execute(
                text("SELECT set_config('app.scope', :s, true), set_config('app.investor_id', :i, true)"),
                {"s": "investor" if investor_id else "all", "i": investor_id or ""},
            )
        yield session

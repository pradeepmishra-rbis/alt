"""Published interface of the assistant: ask, then record what a person did with the advice."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.assistant.client import McpTools, ToolClient
from aitp.contexts.assistant.gateway import get_model
from aitp.contexts.assistant.graph import Question, build
from aitp.contexts.assistant.models import AssistantRun
from aitp.platform import audit, clock
from aitp.platform.db import session_scope
from aitp.platform.errors import Conflict, NotFound
from aitp.platform.security import STAFF, Principal


def _dsn(url: str) -> str:
    return url.replace("+psycopg", "", 1)


@contextmanager
def checkpoints(url: str | None = None) -> Iterator[PostgresSaver]:
    with Connection.connect(
        _dsn(url or get_settings().app_database_url),
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
        options="-c search_path=assistant",
    ) as connection:
        yield PostgresSaver(connection)


def set_up_checkpoints() -> None:
    """Create LangGraph's own tables as the owner and let the app role use them."""
    settings = get_settings()
    with checkpoints(settings.owner_database_url) as saver:
        saver.setup()
        saver.conn.execute(  # type: ignore[union-attr]
            "GRANT SELECT, INSERT, UPDATE, DELETE ON checkpoints, checkpoint_blobs, checkpoint_writes TO aitp_app"
        )


def spent_today() -> Decimal:
    start = clock.now().replace(hour=0, minute=0, second=0, microsecond=0)
    with session_scope() as session:
        spent = session.scalar(select(func.sum(AssistantRun.cost_usd)).where(AssistantRun.created_at >= start))
    return spent or Decimal(0)


def ask(principal: Principal, question: Question, tools: ToolClient | None = None) -> dict:
    principal.require(*STAFF)
    tools = tools or McpTools(principal)
    run_id, model = uuid.uuid4(), get_model(spent_today())
    with checkpoints() as saver:
        graph = build(tools, model, saver)
        state = graph.invoke(
            {"question": question.question, "document_id": str(question.document_id) if question.document_id else None},
            {"configurable": {"thread_id": str(run_id)}, "recursion_limit": 20},
        )
    waiting = "__interrupt__" in state
    with session_scope() as session:
        session.add(
            AssistantRun(
                id=run_id,
                user=principal.subject,
                question=question.question,
                model=state["written_by"],
                status="AWAITING_REVIEW" if waiting else "ANSWERED",
                result=state["result"],
                tool_calls=tools.log,
                model_calls=model.calls,
                cost_usd=model.cost,
                created_at=clock.now(),
            )
        )
        audit.record(
            session,
            f"ai:{principal.subject}",
            principal.subject,
            principal.role,
            "assistant.answered",
            run_id=run_id,
            agents=state["result"]["agents"],
            tools=[t["tool"] for t in tools.log],
            removed=state["result"]["removed_as_unsupported"],
            model=state["written_by"],
            cost_usd=str(model.cost),
        )
        session.flush()
        return view(session, run_id, principal)


def review(principal: Principal, run_id: uuid.UUID, accept: bool, note: str | None) -> dict:
    """Resume the paused graph with the person's choice. Accepting performs nothing; the person acts elsewhere."""
    with session_scope() as session:
        row = _own(session, run_id, principal, lock=True)
        if row.status != "AWAITING_REVIEW":
            raise Conflict("This advice was already reviewed")
        with checkpoints() as saver:
            build(McpTools(principal), get_model(), saver).invoke(
                Command(resume={"accepted": accept, "by": principal.subject}),
                {"configurable": {"thread_id": str(run_id)}},
            )
        row.status, row.reviewed_at, row.review_note = "ACCEPTED" if accept else "DISMISSED", clock.now(), note
        audit.record(
            session,
            f"ai:{principal.subject}",
            principal.subject,
            principal.role,
            f"assistant.{row.status.lower()}",
            run_id=run_id,
            note=note,
        )
        session.flush()
        return view(session, run_id, principal)


def _own(session: Session, run_id: uuid.UUID, principal: Principal, lock: bool = False) -> AssistantRun:
    row = session.get(AssistantRun, run_id, with_for_update=lock)
    if row is None or row.user != principal.subject:
        raise NotFound("No such conversation")
    return row


def view(session: Session, run_id: uuid.UUID, principal: Principal) -> dict:
    row = _own(session, run_id, principal)
    fields = (
        "id",
        "question",
        "status",
        "model",
        "result",
        "tool_calls",
        "model_calls",
        "cost_usd",
        "created_at",
        "reviewed_at",
        "review_note",
    )
    return {f: getattr(row, f) for f in fields}


def recent(session: Session, principal: Principal) -> list[dict]:
    rows = session.scalars(
        select(AssistantRun)
        .where(AssistantRun.user == principal.subject)
        .order_by(AssistantRun.created_at.desc())
        .limit(20)
    )
    return [view(session, r.id, principal) for r in rows]

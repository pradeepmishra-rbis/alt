"""Published interface of the assistant: ask, then record what a person did with the advice."""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import case, cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.assistant import graph, investigation
from aitp.contexts.assistant.client import McpTools, ToolClient
from aitp.contexts.assistant.gateway import OFFLINE, Model, OfflineModel, get_model
from aitp.contexts.assistant.graph import Question
from aitp.contexts.assistant.models import AssistantRun
from aitp.platform import audit, clock
from aitp.platform.db import session_scope
from aitp.platform.errors import Conflict, NotFound
from aitp.platform.security import STAFF, Principal

log = logging.getLogger("aitp.ai")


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


STALE = timedelta(minutes=5)  # longer than any investigation can take
AT_ONCE = 3  # investigations of one person


def spent_today(besides: uuid.UUID | None = None) -> Decimal:
    """What today's questions cost. One that is still running counts with the most that it may cost."""
    start = clock.now().replace(hour=0, minute=0, second=0, microsecond=0)
    cost = case((AssistantRun.status == "RUNNING", get_settings().llm_run_limit_usd), else_=AssistantRun.cost_usd)
    query = select(func.sum(cost)).where(AssistantRun.created_at >= start)
    if besides:
        query = query.where(AssistantRun.id != besides)
    with session_scope() as session:
        return session.scalar(query) or Decimal(0)


def start(principal: Principal, question: Question) -> dict:
    """Open an investigation. carry_out does the work, and the person can watch it with view."""
    principal.require(*STAFF)
    with session_scope() as session:
        running = select(func.count()).where(
            AssistantRun.user == principal.subject,
            AssistantRun.status == "RUNNING",
            AssistantRun.created_at > clock.now() - STALE,
        )
        if (session.scalar(running) or 0) >= AT_ONCE:
            raise Conflict("Wait until one of your running questions is answered")
        row = AssistantRun(
            id=uuid.uuid4(),
            user=principal.subject,
            question=question.question,
            model="",
            status="RUNNING",
            result={},
            tool_calls=[],
            created_at=clock.now(),
        )
        session.add(row)
        session.flush()
        return view(session, row.id, principal)


def carry_out(principal: Principal, run_id: uuid.UUID, question: Question, tools: ToolClient | None = None) -> None:
    """Investigate and store the answer. Whatever happens, the run does not stay open and its cost is kept."""
    tools, model = tools or McpTools(principal), get_model(spent_today(besides=run_id))
    asked = {"question": question.question, "document_id": str(question.document_id) if question.document_id else None}

    def emit(event: dict) -> None:
        step = {"at": clock.now().isoformat(), **event}
        with session_scope() as session:
            grown = AssistantRun.progress.op("||")(cast([step], JSONB))
            session.execute(update(AssistantRun).where(AssistantRun.id == run_id).values(progress=grown))

    state, writer, status = None, model.name, "FAILED"
    try:
        with checkpoints() as saver:
            state, writer = _investigate(run_id, asked, tools, model, saver, emit)
        status = "AWAITING_REVIEW" if "__interrupt__" in state else "ANSWERED"
    except Exception:
        log.exception("the investigation failed")
    result = state["result"] if state else {}
    with session_scope() as session:
        row = session.get_one(AssistantRun, run_id, with_for_update=True)
        row.status, row.model, row.result = status, writer, result
        row.tool_calls, row.model_calls, row.cost_usd = tools.log, model.calls, model.cost
        audit.record(
            session,
            f"ai:{principal.subject}",
            principal.subject,
            principal.role,
            "assistant.answered" if state else "assistant.failed",
            run_id=run_id,
            agents=result.get("agents", []),
            tools=[t["tool"] for t in tools.log],
            removed=result.get("removed_as_unsupported", 0),
            refused=len(result.get("refused", [])),
            route=result.get("route"),
            model=writer,
            cost_usd=str(model.cost),
        )


def ask(principal: Principal, question: Question, tools: ToolClient | None = None) -> dict:
    """Ask and wait for the answer."""
    run_id = start(principal, question)["id"]
    carry_out(principal, run_id, question, tools)
    with session_scope() as session:
        return view(session, run_id, principal)


def _thread(run_id: uuid.UUID, route: str) -> dict:
    """Each route has its own checkpoints, so a fallback never continues a half-finished investigation."""
    return {"configurable": {"thread_id": f"{run_id}:{route}"}, "recursion_limit": 40}


def _investigate(
    run_id: uuid.UUID, asked: dict, tools: ToolClient, model: Model, saver: PostgresSaver, emit: graph.Emit
) -> tuple[dict, str]:
    """The model leads if there is one. If it fails, or stops before finding anything, the fixed route answers."""
    problem = None
    if not model.offline:
        state = investigation.build(tools, model, saver, emit).invoke(asked, _thread(run_id, "model"))
        problem = state.get("failed") or (state.get("stopped") if not state.get("evidence") else None)
        if not problem:
            return state, model.name
        emit({"kind": "fallback", "text": f"{problem} The fixed rules take over."})
    state = graph.build(tools, saver, emit).invoke(asked, _thread(run_id, "rules"))
    if problem:
        state["result"]["fallback"] = f"{problem} The fixed rules answered instead."
    return state, OFFLINE


def review(principal: Principal, run_id: uuid.UUID, accept: bool, note: str | None) -> dict:
    """Resume the paused graph with the person's choice. Accepting performs nothing; the person acts elsewhere."""
    with session_scope() as session:
        row = _own(session, run_id, principal, lock=True)
        if row.status != "AWAITING_REVIEW":
            raise Conflict("This advice was already reviewed")
        with checkpoints() as saver:
            tools, route = McpTools(principal), row.result["route"]
            # Resuming only records the choice, so it needs no language model.
            flow = investigation.build(tools, OfflineModel(), saver) if route == "model" else graph.build(tools, saver)
            flow.invoke(
                Command(resume={"accepted": accept, "by": principal.subject}),
                _thread(run_id, route),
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
    return {**_summary(row), "progress": row.progress}


def _summary(row: AssistantRun) -> dict:
    fields = (
        "id",
        "question",
        "model",
        "tool_calls",
        "model_calls",
        "cost_usd",
        "created_at",
        "reviewed_at",
        "review_note",
    )
    # A run whose server stopped can never finish.
    lost = row.status == "RUNNING" and row.created_at < clock.now() - STALE
    status = "FAILED" if lost else row.status
    return {**{f: getattr(row, f) for f in fields}, "status": status, "result": row.result or None}


def recent(session: Session, principal: Principal) -> list[dict]:
    rows = session.scalars(
        select(AssistantRun)
        .where(AssistantRun.user == principal.subject)
        .order_by(AssistantRun.created_at.desc())
        .limit(20)
    )
    return [_summary(r) for r in rows]

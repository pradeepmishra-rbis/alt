import os
import subprocess
import sys
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient

ADMIN = os.environ.get("AITP_TEST_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
NAME = f"aitp_test_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
HOST = ADMIN.split("@")[1].split("/")[0]
MCP_PORT = str(8191 + int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:]))
os.environ.update(
    AITP_OWNER_DATABASE_URL=f"postgresql+psycopg://{ADMIN.split('://')[1].split('@')[0]}@{HOST}/{NAME}",
    AITP_APP_DATABASE_URL=f"postgresql+psycopg://aitp_app:aitp_app@{HOST}/{NAME}",
    AITP_LEDGER_DATABASE_URL=f"postgresql+psycopg://aitp_ledger:aitp_ledger@{HOST}/{NAME}",
    AITP_CONSUMER_BACKOFF_SECONDS="0",
    AITP_CONSUMER_MAX_ATTEMPTS="3",
    AITP_RATE_LIMIT_PER_MINUTE="100000",
    AITP_LLM_MODEL="",
    AITP_REDIS_URL="",
    AITP_MCP_URL=f"http://127.0.0.1:{MCP_PORT}/mcp",
)

from aitp import demo_idp  # noqa: E402
from aitp.contexts.approval import service as approval  # noqa: E402
from aitp.contexts.assistant import knowledge  # noqa: E402
from aitp.contexts.assistant.service import set_up_checkpoints  # noqa: E402
from aitp.contexts.investor import service as investor  # noqa: E402
from aitp.contexts.ledger import service as ledger  # noqa: E402
from aitp.contexts.reconciliation import service as reconciliation  # noqa: E402
from aitp.contexts.transaction import service as transaction  # noqa: E402
from aitp.partner.local import LocalSponsor  # noqa: E402
from aitp.partner.sponsor import use_sponsor  # noqa: E402
from aitp.platform import clock, security  # noqa: E402
from aitp.platform.db import session_scope  # noqa: E402
from aitp.platform.messaging import drain  # noqa: E402
from aitp.seed import as_persona, reference_data  # noqa: E402
from aitp.workflow import CONSUMERS  # noqa: E402


def pytest_addoption(parser):
    """A run with a language model costs money, so it happens only when these are given."""
    parser.addoption("--assistant-model", help="score this model, for example anthropic:claude-sonnet-5-6")
    parser.addoption("--assistant-runs", type=int, default=3, help="how often to run each case")
    parser.addoption("--assistant-budget", type=Decimal, default=Decimal(20), help="stop at this many dollars")
    parser.addoption("--assistant-report", help="write every score to this JSON file")


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
        c.execute("SELECT pg_advisory_lock(99)")  # roles are shared by parallel test workers
        c.execute(f"CREATE DATABASE {NAME}")
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], check=True, cwd=Path(__file__).parent.parent
        )
    set_up_checkpoints()
    with session_scope() as s:
        knowledge.load_library(s)
    reference_data()
    yield


@pytest.fixture(scope="session", autouse=True)
def signing_key():
    """Tokens are really signed and verified; only the key download is replaced."""

    class Keys:
        def get_signing_key_from_jwt(self, _):
            return SimpleNamespace(key=demo_idp.KEY.public_key())

    original, security._jwks = security._jwks, lambda _: Keys()
    yield
    security._jwks = original


def bearer(user: str, otp: bool = False) -> str:
    p = demo_idp.PERSONAS[user]
    return demo_idp.issue(p.id, p.name, p.roles, p.investor_id, otp=otp)


class Api:
    def __init__(self, client: TestClient):
        self.client = client

    def __call__(self, user, method, path, otp=False, key=None, **kw):
        headers = {"authorization": f"Bearer {bearer(user, otp)}", "idempotency-key": key or uuid.uuid4().hex}
        return self.client.request(method, f"/api/v1{path}", headers=headers, **kw)


@pytest.fixture(scope="session")
def api():
    from aitp.api.main import app

    with TestClient(app, raise_server_exceptions=False) as client:
        yield Api(client)


@pytest.fixture(scope="session")
def mcp_url():
    """The real MCP server on a local port."""
    from aitp import mcp_server

    port = int(MCP_PORT)
    server = uvicorn.Server(uvicorn.Config(mcp_server.create_app(), port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def sponsor():
    local = LocalSponsor()
    use_sponsor(local)
    yield local
    use_sponsor(None)


@pytest.fixture
def owner_db():
    with psycopg.connect(f"{ADMIN.rsplit('/', 1)[0]}/{NAME}") as c:
        yield c


class Flow:
    """Drives one subscription the way people would."""

    def __init__(self, sponsor: LocalSponsor):
        self.sponsor = sponsor

    def new_investor(self, cash="1000000", **changes):
        data = dict(
            legal_name=f"Test {uuid.uuid4().hex[:8]}",
            email="t@example.com",
            tax_id="000-00-0000",
            risk_class="AGGRESSIVE",
            annual_income=Decimal(500000),
            net_worth=Decimal(20000000),
            investable_assets=Decimal(20000000),
            accredited=True,
            qualified_purchaser=True,
            documents_on_file=["ACCREDITATION_LETTER", "TAX_FORM"],
        )
        kyc = changes.pop("kyc_status", "VERIFIED")
        with session_scope() as s:
            who = investor.create(s, investor.NewInvestor(**{**data, **changes}), as_persona("priya"), kyc)
            if Decimal(cash):
                ledger.deposit(s, who.accounts[0]["number"], Decimal(cash), f"dep-{who.id}", clock.today())
        self.run()
        return who

    def run(self):
        return drain(CONSUMERS)

    def draft(self, who, fund="NGP4", commitment="100000", signed=True, by="priya"):
        with session_scope() as s:
            return transaction.create(
                s,
                transaction.NewSubscription(
                    investor_id=who.id,
                    investor_account=who.accounts[0]["number"],
                    fund_code=fund,
                    commitment=Decimal(commitment),
                    agreement_signed=signed,
                ),
                as_persona(by),
            )["id"]

    def submit(self, who, by="priya", mode="confirm", **kw):
        tid = self.draft(who, by=by, **kw)
        self.sponsor.book.modes[str(tid)] = mode
        self.act(transaction.submit, tid, by)
        return tid

    def act(self, fn, tid, user, *args):
        with session_scope() as s:
            result = fn(s, tid, as_persona(user), *args)
        self.run()
        return result

    def approve(self, tid, *users):
        for user in users or ("marcus",):
            with session_scope() as s:
                approval.decide(s, as_persona(user), tid, True, None)
        self.run()

    def settle(self, tid):
        self.act(transaction.instruct, tid, "tomas")
        self.sponsor.answer()
        self.run()

    def settled(self, who, **kw):
        tid = self.submit(who, **kw)
        self.approve(tid)
        self.settle(tid)
        return tid

    def reconcile(self):
        with session_scope() as s:
            reconciliation.ingest(
                s, [reconciliation.StatementRecord.model_validate(r) for r in self.sponsor.statement()], "API"
            )
            result = reconciliation.run(s)
        self.run()
        return result

    def get(self, tid):
        with session_scope() as s:
            return transaction.get(s, tid)

    def cash(self, who):
        with session_scope() as s:
            c = ledger.cash(s, who.accounts[0]["number"])
            return c["available"], c["reserved"]

    def purposes(self, tid):
        with session_scope() as s:
            return sorted(j["purpose"] for j in ledger.journals(s, reference=str(tid)))


@pytest.fixture
def flow(sponsor):
    return Flow(sponsor)

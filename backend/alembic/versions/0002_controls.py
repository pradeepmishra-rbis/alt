"""Database-level controls: roles, balance check, immutability, closed state machine, row-level security.

These hold even if application code is wrong.
"""

from sqlalchemy.engine import make_url

from aitp.config import get_settings
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# A copy of the state machine at this revision. A test fails if the code and this list drift apart.
ALLOWED = """
DRAFT SUBMITTED|DRAFT CANCELLED|SUBMITTED ELIGIBILITY_PENDING|ELIGIBILITY_PENDING ELIGIBILITY_APPROVED|
ELIGIBILITY_PENDING ELIGIBILITY_REJECTED|ELIGIBILITY_REJECTED ELIGIBILITY_PENDING|ELIGIBILITY_REJECTED REJECTED|
ELIGIBILITY_APPROVED FUNDING_PENDING|FUNDING_PENDING FUNDING_RESERVED|FUNDING_RESERVED APPROVAL_PENDING|
APPROVAL_PENDING APPROVED|APPROVAL_PENDING REJECTED|APPROVAL_PENDING CANCELLED|APPROVED SETTLEMENT_PENDING|
APPROVED CANCELLED|SETTLEMENT_PENDING SETTLED|SETTLEMENT_PENDING FAILED|SETTLED RECONCILIATION_PENDING|
RECONCILIATION_PENDING RECONCILED|ELIGIBILITY_PENDING EXCEPTION|FUNDING_PENDING EXCEPTION|APPROVED EXCEPTION|
SETTLEMENT_PENDING EXCEPTION|RECONCILIATION_PENDING EXCEPTION|EXCEPTION ELIGIBILITY_PENDING|EXCEPTION FUNDING_PENDING|
EXCEPTION APPROVED|EXCEPTION SETTLEMENT_PENDING|EXCEPTION RECONCILIATION_PENDING|EXCEPTION SETTLED|
EXCEPTION RECONCILED|EXCEPTION FAILED
"""

ALL = (
    "platform, investor, product, eligibility, txn, funding, approval, settlement, ledger, position, recon, "
    "document, assistant"
)
INVESTOR_TABLES = {
    "investor.investor": "id",
    "investor.account": "investor_id",
    "txn.subscription": "investor_id",
    "position.position": "investor_id",
    "document.document": "investor_id",
    "assistant.private_chunk": "investor_id",
}


def upgrade() -> None:
    op.execute("CREATE SEQUENCE txn.reference_seq START 10001")
    op.execute("CREATE SEQUENCE recon.break_seq START 1001")

    # Roles. Passwords come from the settings; aitp.migrate applies them again on every run.
    settings = get_settings()
    for url in (settings.app_database_url, settings.ledger_database_url):
        login = make_url(url)
        role, password = login.username, str(login.password).replace("'", "''")
        op.execute(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
            f"THEN CREATE ROLE {role} LOGIN PASSWORD '{password}'; END IF; END $$"
        )
    op.execute(f"GRANT USAGE ON SCHEMA {ALL} TO aitp_app")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {ALL} TO aitp_app")
    op.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA {ALL} TO aitp_app")
    op.execute("GRANT DELETE ON assistant.chunk, assistant.private_chunk TO aitp_app")
    op.execute("REVOKE INSERT, UPDATE ON ledger.account, ledger.journal, ledger.journal_line FROM aitp_app")
    op.execute(
        "REVOKE UPDATE ON platform.audit, eligibility.decision, approval.decision, txn.state_change FROM aitp_app"
    )
    op.execute("REVOKE INSERT, UPDATE ON txn.allowed_transition FROM aitp_app")

    op.execute("GRANT USAGE ON SCHEMA ledger, platform TO aitp_ledger")
    op.execute(
        "GRANT SELECT, INSERT ON ledger.journal, ledger.journal_line, platform.audit, platform.outbox TO aitp_ledger"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON ledger.account, platform.inbox TO aitp_ledger")
    op.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA ledger, platform TO aitp_ledger")

    # Append-only tables, enforced for every role including the owner.
    op.execute("""
        CREATE FUNCTION platform.refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation'; END $$
    """)
    for table in (
        "ledger.journal",
        "ledger.journal_line",
        "platform.audit",
        "eligibility.decision",
        "approval.decision",
        "txn.state_change",
    ):
        op.execute(
            f"CREATE TRIGGER append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION platform.refuse_change()"
        )
        op.execute(
            f"CREATE TRIGGER no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION platform.refuse_change()"
        )

    # Debits must equal credits when the transaction commits.
    op.execute("""
        CREATE FUNCTION ledger.check_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            target uuid := (to_jsonb(NEW) ->> CASE TG_TABLE_NAME WHEN 'journal' THEN 'id' ELSE 'journal_id' END)::uuid;
            debits numeric; credits numeric; n int;
        BEGIN
            SELECT coalesce(sum(amount) FILTER (WHERE side = 'D'), 0),
                   coalesce(sum(amount) FILTER (WHERE side = 'C'), 0), count(*)
              INTO debits, credits, n FROM ledger.journal_line WHERE journal_id = target;
            IF n < 2 OR debits <> credits THEN
                RAISE EXCEPTION 'journal % does not balance: debits %, credits %', target, debits, credits
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END $$
    """)
    op.execute(
        "CREATE CONSTRAINT TRIGGER balanced AFTER INSERT ON ledger.journal DEFERRABLE INITIALLY DEFERRED "
        "FOR EACH ROW EXECUTE FUNCTION ledger.check_balanced()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER balanced AFTER INSERT ON ledger.journal_line DEFERRABLE INITIALLY DEFERRED "
        "FOR EACH ROW EXECUTE FUNCTION ledger.check_balanced()"
    )
    op.execute(
        "ALTER TABLE ledger.account ADD CONSTRAINT not_below_zero CHECK (NOT floor_zero OR "
        "CASE normal_side WHEN 'D' THEN debits - credits ELSE credits - debits END >= 0)"
    )

    # Closed state machine.
    for pair in ALLOWED.replace("\n", "").split("|"):
        source, target = pair.split()
        op.execute(f"INSERT INTO txn.allowed_transition VALUES ('{source}', '{target}')")
    op.execute("""
        CREATE FUNCTION txn.check_transition() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'DRAFT' THEN RAISE EXCEPTION 'a transaction starts in DRAFT'
                    USING ERRCODE = 'check_violation'; END IF;
            ELSIF NEW.state <> OLD.state AND NOT EXISTS (
                SELECT 1 FROM txn.allowed_transition WHERE from_state = OLD.state AND to_state = NEW.state
            ) THEN
                RAISE EXCEPTION 'transition % to % is not allowed', OLD.state, NEW.state
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER closed_state_machine BEFORE INSERT OR UPDATE ON txn.subscription "
        "FOR EACH ROW EXECUTE FUNCTION txn.check_transition()"
    )

    # An investor session sees only its own rows. With no scope set, it sees nothing.
    for table, column in INVESTOR_TABLES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} TO aitp_app USING (current_setting('app.scope', true) = 'all' OR "
            f"(current_setting('app.scope', true) = 'investor' AND "
            f"{column}::text = current_setting('app.investor_id', true)))"
        )


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup; dropping financial controls is not supported")

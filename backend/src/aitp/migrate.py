"""Bring the database up to date. Run once before anything else starts."""

from pathlib import Path

import psycopg
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import make_url

from aitp.config import get_settings
from aitp.contexts.assistant.service import set_up_checkpoints
from alembic import command


def set_role_passwords() -> None:
    """Role passwords always follow the settings, so changing the secret and re-running this rotates them."""
    settings = get_settings()
    owner = make_url(settings.owner_database_url).set(drivername="postgresql")
    with psycopg.connect(owner.render_as_string(hide_password=False)) as c:
        for url in (settings.app_database_url, settings.ledger_database_url):
            login = make_url(url)
            c.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(login.username or ""), sql.Literal(login.password or "")
                )
            )


def main() -> None:
    root = Path(__file__).parents[2]
    command.upgrade(Config(str(root / "alembic.ini")), "head")
    set_role_passwords()
    set_up_checkpoints()


if __name__ == "__main__":
    main()

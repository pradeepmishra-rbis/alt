"""Bring the database up to date. Run once before anything else starts."""

from pathlib import Path

from alembic.config import Config

from aitp.contexts.assistant.service import set_up_checkpoints
from alembic import command


def main() -> None:
    root = Path(__file__).parents[2]
    command.upgrade(Config(str(root / "alembic.ini")), "head")
    set_up_checkpoints()


if __name__ == "__main__":
    main()

"""Keep the steps of an investigation, so that a person can watch it."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("run", sa.Column("progress", JSONB, nullable=False, server_default="[]"), schema="assistant")


def downgrade() -> None:
    op.drop_column("run", "progress", schema="assistant")

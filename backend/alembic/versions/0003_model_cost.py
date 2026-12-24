"""Record what each language model call used and cost."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("run", sa.Column("model_calls", JSONB, nullable=False, server_default="[]"), schema="assistant")
    op.add_column(
        "run", sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False, server_default="0"), schema="assistant"
    )


def downgrade() -> None:
    op.drop_column("run", "cost_usd", schema="assistant")
    op.drop_column("run", "model_calls", schema="assistant")

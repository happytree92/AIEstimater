"""Separate extraction review from approval for reuse."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.add_column("reconciliations", sa.Column("approved_chain", sa.Text, unique=True))
    op.add_column(
        "reconciliations", sa.Column("decision", sa.Integer, nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("reconciliations", "decision")
    op.drop_column("reconciliations", "approved_chain")

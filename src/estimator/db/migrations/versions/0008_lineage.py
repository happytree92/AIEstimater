"""Capture immutable ancestor revision and conversation boundaries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.add_column("estimates", sa.Column("ancestors", JSONB))


def downgrade() -> None:
    op.execute("LOCK TABLE estimates IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM estimates WHERE ancestors IS NOT NULL)")
    ):
        raise RuntimeError("Branch history exists. Restore a pre-upgrade backup instead.")
    op.drop_column("estimates", "ancestors")

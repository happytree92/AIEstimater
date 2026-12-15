"""Capture immutable ancestor revision and conversation boundaries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.add_column("estimates", sa.Column("ancestors", JSONB))


def downgrade() -> None:
    op.drop_column("estimates", "ancestors")

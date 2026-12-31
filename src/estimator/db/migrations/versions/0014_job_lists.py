"""Keep the shop's own job lists."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    op.create_table(
        "job_lists",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("work", sa.Text, nullable=False),
        sa.Column("car", JSONB, nullable=False),
        sa.Column("lines", JSONB, nullable=False),
        sa.Column("set_aside", sa.Boolean, nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    # The saved lists go with it. Only a backup brings them back.
    op.drop_table("job_lists")

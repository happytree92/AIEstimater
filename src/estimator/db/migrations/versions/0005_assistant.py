"""Separate estimate conversations, usage reservations and shop instruction revisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.add_column("shop_settings", sa.Column("assistant", JSONB, nullable=True))
    op.create_table(
        "assistant_events",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("estimate_id", sa.BigInteger, sa.ForeignKey("estimates.id")),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("data", JSONB, nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_assistant_job", "assistant_events", ["estimate_id", "kind", "id"])


def downgrade() -> None:
    op.drop_table("assistant_events")
    op.drop_column("shop_settings", "assistant")

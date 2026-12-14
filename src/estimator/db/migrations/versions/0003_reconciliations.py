"""Private historical evidence, separate from working drafts and frozen exports."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "reconciliations",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("estimate_id", sa.BigInteger),
        sa.Column("revision", sa.Integer),
        sa.Column("original", sa.LargeBinary),
        sa.Column("estimate_hash", sa.Text, unique=True, nullable=False),
        sa.Column("invoice", sa.LargeBinary, nullable=False),
        sa.Column("invoice_hash", sa.Text, unique=True, nullable=False),
        sa.Column("invoice_ref", sa.Text, unique=True, nullable=False),
        sa.Column("review", JSONB, nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["estimate_id", "revision"],
            ["estimate_exports.estimate_id", "estimate_exports.revision"],
        ),
        sa.UniqueConstraint("estimate_id", "revision"),
    )


def downgrade() -> None:
    op.drop_table("reconciliations")

"""Add the single-shop workspace. All changes are additive."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "estimates",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("generation", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("document", JSONB, nullable=False),
        sa.Column(
            "modified", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "estimate_exports",
        sa.Column("estimate_id", sa.BigInteger, sa.ForeignKey("estimates.id"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("pdf", sa.LargeBinary, nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "shop_settings",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("preferences", JSONB, nullable=False),
    )
    op.create_table(
        "catalogue",
        sa.Column("external_id", sa.Text, primary_key=True),
        sa.Column("details", JSONB, nullable=False),
        sa.Column("lookup", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("catalogue")
    op.drop_table("shop_settings")
    op.drop_table("estimate_exports")
    op.drop_table("estimates")

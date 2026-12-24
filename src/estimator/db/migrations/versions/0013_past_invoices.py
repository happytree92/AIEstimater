"""Keep past invoices from a QuickBooks file."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.create_table(
        "past_invoices",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("ref", sa.Text, nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("lines", JSONB, nullable=False),
        sa.Column("notes", JSONB, nullable=False),
        sa.Column("car", JSONB),
        sa.Column("vehicle_text", sa.Text, nullable=False),
        sa.Column("estimates", JSONB, nullable=False),
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=False),
        sa.Column("tax", sa.Numeric(14, 2), nullable=False),
        sa.Column("total", sa.Numeric(14, 2), nullable=False),
        sa.Column("flags", JSONB, nullable=False),
        sa.Column("off", sa.Boolean, nullable=False),
        sa.Column("digest", sa.Text, nullable=False),
        sa.Column("reader_version", sa.Integer, nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # T-1 and t-1 are the same invoice.
    op.create_index("uq_past_invoices_ref", "past_invoices", [sa.text("lower(ref)")], unique=True)


def downgrade() -> None:
    # The imported jobs go with it. The same file brings them back, but not what was left out.
    op.drop_table("past_invoices")

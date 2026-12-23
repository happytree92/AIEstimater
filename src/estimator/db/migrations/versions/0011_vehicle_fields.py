"""Keep the vehicle of a past job as fields."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.add_column("reconciliations", sa.Column("car", JSONB))


def downgrade() -> None:
    # 0.10.1 leaves out a quote's `car`. Versions before it can't open a quote that has one.
    op.execute("UPDATE estimates SET document = document - 'car' WHERE document ? 'car'")
    op.execute(
        "UPDATE estimate_exports SET snapshot = snapshot #- '{document,car}' "
        "WHERE snapshot -> 'document' ? 'car'"
    )
    op.drop_column("reconciliations", "car")

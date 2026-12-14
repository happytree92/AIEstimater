"""Optional job identities, private build notes and confirmed invoice hour units."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    for table, column in (("customers", "customer_id"), ("vehicles", "vehicle_id")):
        op.create_table(
            table,
            sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
            sa.Column("label", sa.Text, nullable=False),
        )
        op.add_column("estimates", sa.Column(column, sa.BigInteger, sa.ForeignKey(table + ".id")))
    op.add_column("estimates", sa.Column("build", JSONB))
    op.add_column("reconciliations", sa.Column("hour_rows", JSONB))


def downgrade() -> None:
    op.drop_column("reconciliations", "hour_rows")
    op.drop_column("estimates", "build")
    for table, column in (("vehicles", "vehicle_id"), ("customers", "customer_id")):
        op.drop_column("estimates", column)
        op.drop_table(table)

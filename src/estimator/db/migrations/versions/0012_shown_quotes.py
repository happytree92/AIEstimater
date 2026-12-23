"""Remember which version of a quote the chat showed last."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("estimates", sa.Column("shown_generation", sa.Integer))


def downgrade() -> None:
    # Suggested values and the wait for the owner's yes stay in the drafts. 0.10.1 ignores them
    # and asks. Taking them out would let a quote that nobody accepted pass after an upgrade.
    op.drop_column("estimates", "shown_generation")

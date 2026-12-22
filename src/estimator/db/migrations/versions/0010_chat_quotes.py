"""Link a draft to the chat that started it."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.add_column("estimates", sa.Column("chat_ref", sa.Text))
    op.create_index("ix_estimates_chat_ref", "estimates", ["chat_ref"])


def downgrade() -> None:
    op.drop_index("ix_estimates_chat_ref", "estimates")
    op.drop_column("estimates", "chat_ref")

"""Keep the default markup and card fee apart from settings that earlier versions read."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.add_column("shop_settings", sa.Column("pricing", JSONB))


def downgrade() -> None:
    op.drop_column("shop_settings", "pricing")

"""Link a draft to the chat that started it."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.add_column("estimates", sa.Column("chat_ref", sa.Text))
    op.create_index("ix_estimates_chat_ref", "estimates", ["chat_ref"])


def downgrade() -> None:
    # Earlier versions reject a line's `source`. The chat links are lost for good.
    for table, column, path in (
        ("estimates", "document", "lines"),
        ("estimate_exports", "snapshot", "document,lines"),
    ):
        op.execute(
            f"""
            UPDATE {table} SET {column} = jsonb_set({column}, '{{{path}}}', (
                SELECT coalesce(jsonb_agg(line - 'source' ORDER BY position), '[]'::jsonb)
                FROM jsonb_array_elements({column} #> '{{{path}}}')
                    WITH ORDINALITY AS t(line, position)
            ))
            WHERE jsonb_path_exists({column}, '$.{path.replace(",", ".")}[*].source')
            """  # noqa: S608 - the names are the constants above
        )
    op.drop_index("ix_estimates_chat_ref", "estimates")
    op.drop_column("estimates", "chat_ref")

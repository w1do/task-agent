from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from crm_core.config import resolve_search_config

revision: str = "0007_search_tsv"
down_revision: str | None = "0006_background_migrations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    config = resolve_search_config()
    op.execute(
        sa.text(
            f"ALTER TABLE records ADD COLUMN search_tsv tsvector GENERATED ALWAYS AS "
            f"(to_tsvector('{config}', coalesce(jsonb_path_query_array(data, '$.*')::text, ''))) "
            "STORED",
        ),
    )
    op.create_index(
        "ix_records_search_tsv",
        "records",
        ["search_tsv"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.drop_index("ix_records_search_tsv", table_name="records")
    op.execute(sa.text("ALTER TABLE records DROP COLUMN search_tsv"))

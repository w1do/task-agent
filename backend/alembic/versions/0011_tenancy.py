from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0011_tenancy"
down_revision: str | None = "0010_auth_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TENANT_TABLES = (
    "collections",
    "fields",
    "collection_versions",
    "menu_items",
    "records",
    "users",
    "collection_permissions",
    "drafts",
    "audit_log",
    "module_registrations",
    "data_snapshots",
    "record_versions",
    "migration_jobs",
    "api_keys",
    "roles",
    "user_roles",
    "module_trusts",
    "auth_sessions",
    "refresh_tokens",
    "password_reset_tokens",
)


def _sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _alter(table: str):
    return op.batch_alter_table(table, recreate="always" if _sqlite() else "auto")


def _add_tenant(table: str) -> None:
    with _alter(table) as batch:
        batch.add_column(
            sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        )
        batch.create_foreign_key(
            f"fk_{table}_tenant_id",
            "tenants",
            ["tenant_id"],
            ["id"],
        )
        batch.create_index(f"ix_{table}_tenant_id", ["tenant_id"])


def _remove_tenant(table: str) -> None:
    with _alter(table) as batch:
        batch.drop_index(f"ix_{table}_tenant_id")
        batch.drop_constraint(f"fk_{table}_tenant_id", type_="foreignkey")
        batch.drop_column("tenant_id")


def _replace_unique_index_with_constraint(
    table: str,
    old_index: str,
    index_columns: list[str],
    constraint: str,
    constraint_columns: list[str],
) -> None:
    with _alter(table) as batch:
        batch.drop_index(old_index)
        batch.create_index(old_index, index_columns)
        batch.create_unique_constraint(constraint, constraint_columns)


def _restore_unique_constraint_to_index(
    table: str,
    old_index: str,
    index_columns: list[str],
    constraint: str,
) -> None:
    with _alter(table) as batch:
        batch.drop_constraint(constraint, type_="unique")
        batch.drop_index(old_index)
        batch.create_index(old_index, index_columns, unique=True)


def _replace_unique_constraint(
    table: str,
    old_name: str,
    new_name: str,
    columns: list[str],
) -> None:
    with _alter(table) as batch:
        batch.drop_constraint(old_name, type_="unique")
        batch.create_unique_constraint(new_name, columns)


def _restore_unique_constraint(
    table: str,
    old_name: str,
    new_name: str,
    columns: list[str],
) -> None:
    with _alter(table) as batch:
        batch.drop_constraint(old_name, type_="unique")
        batch.create_unique_constraint(new_name, columns)


def _create_settings() -> None:
    op.create_table(
        "settings",
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("value", JSON_TYPE, nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("tenant_id", "key"),
    )
    op.create_index("ix_settings_tenant_id", "settings", ["tenant_id"])


def _migrate_settings() -> None:
    op.create_table(
        "settings_new",
        sa.Column("tenant_id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("value", JSON_TYPE, nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("tenant_id", "key"),
    )
    op.execute(
        sa.text(
            "INSERT INTO settings_new (tenant_id, key, value, updated_at) "
            "SELECT 1, key, value, updated_at FROM settings",
        ),
    )
    op.drop_table("settings")
    op.rename_table("settings_new", "settings")
    op.create_index("ix_settings_tenant_id", "settings", ["tenant_id"])


def _restore_settings() -> None:
    op.create_table(
        "settings_old",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("value", JSON_TYPE, nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.execute(
        sa.text(
            "INSERT INTO settings_old (key, value, updated_at) "
            "SELECT key, value, updated_at FROM settings WHERE tenant_id = 1",
        ),
    )
    op.drop_index("ix_settings_tenant_id", table_name="settings")
    op.drop_table("settings")
    op.rename_table("settings_old", "settings")


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)
    op.execute(
        sa.text(
            "INSERT INTO tenants (id, slug, name, created_at) "
            "VALUES (1, 'default', 'Default', CURRENT_TIMESTAMP)",
        ),
    )
    for table in TENANT_TABLES:
        _add_tenant(table)

    _replace_unique_index_with_constraint(
        "collections",
        "ix_collections_slug",
        ["slug"],
        "uq_collections_tenant_slug",
        ["tenant_id", "slug"],
    )
    _replace_unique_constraint(
        "fields",
        "uq_fields_collection_key",
        "uq_fields_tenant_collection_key",
        ["tenant_id", "collection_id", "key"],
    )
    _replace_unique_constraint(
        "collection_versions",
        "uq_versions_collection_version",
        "uq_versions_tenant_collection_version",
        ["tenant_id", "collection_id", "version"],
    )
    with _alter("menu_items") as batch:
        batch.drop_constraint("uq_menu_items_parent_label", type_="unique")
        batch.create_unique_constraint(
            "uq_menu_items_tenant_parent_label",
            ["tenant_id", "parent_id", "label"],
        )
        batch.drop_index("uq_menu_items_root_label")
    op.create_index(
        "uq_menu_items_root_tenant_label",
        "menu_items",
        ["tenant_id", "label"],
        unique=True,
        sqlite_where=sa.text("parent_id IS NULL"),
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    _replace_unique_index_with_constraint(
        "users",
        "ix_users_email",
        ["email"],
        "uq_users_tenant_email",
        ["tenant_id", "email"],
    )
    _replace_unique_constraint(
        "collection_permissions",
        "uq_permissions_user_collection",
        "uq_permissions_tenant_user_collection",
        ["tenant_id", "user_id", "collection_id"],
    )
    _replace_unique_index_with_constraint(
        "drafts",
        "ix_drafts_idempotency_key",
        ["idempotency_key"],
        "uq_drafts_tenant_idempotency_key",
        ["tenant_id", "idempotency_key"],
    )
    _replace_unique_constraint(
        "record_versions",
        "uq_record_versions_record_version",
        "uq_record_versions_tenant_record_version",
        ["tenant_id", "record_id", "version"],
    )
    _replace_unique_index_with_constraint(
        "api_keys",
        "ix_api_keys_prefix",
        ["prefix"],
        "uq_api_keys_tenant_prefix",
        ["tenant_id", "prefix"],
    )
    _replace_unique_index_with_constraint(
        "api_keys",
        "ix_api_keys_key_hash",
        ["key_hash"],
        "uq_api_keys_tenant_key_hash",
        ["tenant_id", "key_hash"],
    )
    _replace_unique_index_with_constraint(
        "roles",
        "ix_roles_name",
        ["name"],
        "uq_roles_tenant_name",
        ["tenant_id", "name"],
    )
    _replace_unique_index_with_constraint(
        "refresh_tokens",
        "ix_refresh_tokens_token_hash",
        ["token_hash"],
        "uq_refresh_tokens_tenant_hash",
        ["tenant_id", "token_hash"],
    )
    _replace_unique_index_with_constraint(
        "password_reset_tokens",
        "ix_password_reset_tokens_token_hash",
        ["token_hash"],
        "uq_reset_tokens_tenant_hash",
        ["tenant_id", "token_hash"],
    )
    _migrate_settings()


def downgrade() -> None:
    _restore_settings()
    _restore_unique_constraint_to_index(
        "password_reset_tokens",
        "ix_password_reset_tokens_token_hash",
        ["token_hash"],
        "uq_reset_tokens_tenant_hash",
    )
    _restore_unique_constraint_to_index(
        "refresh_tokens",
        "ix_refresh_tokens_token_hash",
        ["token_hash"],
        "uq_refresh_tokens_tenant_hash",
    )
    _restore_unique_constraint_to_index(
        "roles",
        "ix_roles_name",
        ["name"],
        "uq_roles_tenant_name",
    )
    _restore_unique_constraint_to_index(
        "api_keys",
        "ix_api_keys_key_hash",
        ["key_hash"],
        "uq_api_keys_tenant_key_hash",
    )
    _restore_unique_constraint_to_index(
        "api_keys",
        "ix_api_keys_prefix",
        ["prefix"],
        "uq_api_keys_tenant_prefix",
    )
    _restore_unique_constraint(
        "record_versions",
        "uq_record_versions_tenant_record_version",
        "uq_record_versions_record_version",
        ["record_id", "version"],
    )
    _restore_unique_constraint_to_index(
        "drafts",
        "ix_drafts_idempotency_key",
        ["idempotency_key"],
        "uq_drafts_tenant_idempotency_key",
    )
    _restore_unique_constraint(
        "collection_permissions",
        "uq_permissions_tenant_user_collection",
        "uq_permissions_user_collection",
        ["user_id", "collection_id"],
    )
    _restore_unique_constraint_to_index(
        "users",
        "ix_users_email",
        ["email"],
        "uq_users_tenant_email",
    )
    op.drop_index("uq_menu_items_root_tenant_label", table_name="menu_items")
    with _alter("menu_items") as batch:
        batch.drop_constraint("uq_menu_items_tenant_parent_label", type_="unique")
        batch.create_unique_constraint(
            "uq_menu_items_parent_label",
            ["parent_id", "label"],
        )
    op.create_index(
        "uq_menu_items_root_label",
        "menu_items",
        ["label"],
        unique=True,
        sqlite_where=sa.text("parent_id IS NULL"),
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    _restore_unique_constraint(
        "collection_versions",
        "uq_versions_tenant_collection_version",
        "uq_versions_collection_version",
        ["collection_id", "version"],
    )
    _restore_unique_constraint(
        "fields",
        "uq_fields_tenant_collection_key",
        "uq_fields_collection_key",
        ["collection_id", "key"],
    )
    _restore_unique_constraint_to_index(
        "collections",
        "ix_collections_slug",
        ["slug"],
        "uq_collections_tenant_slug",
    )
    for table in reversed(TENANT_TABLES):
        _remove_tenant(table)
    op.drop_index("ix_tenants_slug", table_name="tenants")
    op.drop_table("tenants")

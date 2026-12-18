from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import resolve_search_config
from .db import Base
from .errors import AuditLogImmutableError
from .tenancy import DEFAULT_TENANT_ID, TenantScoped

JSONValue = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Collection(TenantScoped, TimestampMixin, Base):
    __tablename__ = "collections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_collections_tenant_slug"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    icon: Mapped[str | None] = mapped_column(String(80))
    view: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    fields: Mapped[list[Field]] = relationship(
        back_populates="collection",
        cascade="all, delete-orphan",
        order_by="Field.order",
        lazy="selectin",
    )


class Field(TenantScoped, Base):
    __tablename__ = "fields"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "collection_id",
            "key",
            name="uq_fields_tenant_collection_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[str] = mapped_column(String(80), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    collection: Mapped[Collection] = relationship(back_populates="fields")


class View(TenantScoped, TimestampMixin, Base):
    __tablename__ = "views"
    __table_args__ = (
        Index("ix_views_collection_owner", "collection_id", "owner"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="table", nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    owner: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    shared: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class CollectionVersion(TenantScoped, Base):
    __tablename__ = "collection_versions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "collection_id",
            "version",
            name="uq_versions_tenant_collection_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    operation: Mapped[str | None] = mapped_column(String(120))
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class DataSnapshot(TenantScoped, Base):
    __tablename__ = "data_snapshots"
    __table_args__ = (
        Index("ix_data_snapshots_collection_version", "collection_id", "version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int | None] = mapped_column(
        ForeignKey("collections.id", ondelete="SET NULL"),
        index=True,
    )
    collection_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("collection_versions.id", ondelete="SET NULL"),
        index=True,
    )
    collection_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    draft_id: Mapped[int | None] = mapped_column(
        ForeignKey("drafts.id", ondelete="SET NULL"),
        index=True,
    )
    operation: Mapped[str | None] = mapped_column(String(120))
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    records: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class MenuItem(TenantScoped, Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "parent_id",
            "label",
            name="uq_menu_items_tenant_parent_label",
        ),
        Index(
            "uq_menu_items_root_tenant_label",
            "tenant_id",
            "label",
            unique=True,
            sqlite_where=text("parent_id IS NULL"),
            postgresql_where=text("parent_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    icon: Mapped[str | None] = mapped_column(String(80))
    order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("menu_items.id", ondelete="CASCADE"),
        index=True,
    )
    collection_id: Mapped[int | None] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        index=True,
    )


class Record(TenantScoped, TimestampMixin, Base):
    __tablename__ = "records"
    __table_args__ = (
        Index("ix_records_collection_created", "collection_id", "created_at"),
        Index("ix_records_data_gin", "data", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    data: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(200))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    deleted_by: Mapped[str | None] = mapped_column(String(200))


class RecordVersion(TenantScoped, Base):
    __tablename__ = "record_versions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "record_id",
            "version",
            name="uq_record_versions_tenant_record_version",
        ),
        Index("ix_record_versions_record_version", "record_id", "version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)
    data_before: Mapped[dict[str, Any] | None] = mapped_column(JSONValue)
    data_after: Mapped[dict[str, Any] | None] = mapped_column(JSONValue)
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class User(TenantScoped, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(200))
    is_superadmin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    locale: Mapped[str | None] = mapped_column(String(10))

    permissions: Mapped[list[CollectionPermission]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    roles: Mapped[list[Role]] = relationship(
        secondary="user_roles",
        lazy="selectin",
        viewonly=True,
    )


class CollectionPermission(TenantScoped, Base):
    __tablename__ = "collection_permissions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "collection_id",
            name="uq_permissions_tenant_user_collection",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    can_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    can_write: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    field_read_allow: Mapped[list[str] | None] = mapped_column(JSONValue)
    field_read_deny: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    field_write_allow: Mapped[list[str] | None] = mapped_column(JSONValue)
    field_write_deny: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    row_rules: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)

    user: Mapped[User] = relationship(back_populates="permissions")


class Role(TenantScoped, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_roles_tenant_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    permissions: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)


class UserRole(TenantScoped, Base):
    __tablename__ = "user_roles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    )


class ApiKey(TenantScoped, Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("tenant_id", "prefix", name="uq_api_keys_tenant_prefix"),
        UniqueConstraint("tenant_id", "key_hash", name="uq_api_keys_tenant_key_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    prefix: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    scopes: Mapped[list[str]] = mapped_column(JSONValue, default=list, nullable=False)
    legacy: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    @property
    def hash(self) -> str:
        return self.key_hash


class AuthSession(TenantScoped, Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_reason: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class RefreshToken(TenantScoped, Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("tenant_id", "token_hash", name="uq_refresh_tokens_tenant_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class PasswordResetToken(TenantScoped, Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        UniqueConstraint("tenant_id", "token_hash", name="uq_reset_tokens_tenant_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Draft(TenantScoped, TimestampMixin, Base):
    __tablename__ = "drafts"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_drafts_tenant_idempotency_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    operations: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text)
    base_version: Mapped[int | None] = mapped_column(Integer)
    base_versions: Mapped[dict[str, int] | None] = mapped_column(JSONValue)
    rollback_version: Mapped[int | None] = mapped_column(Integer)
    collection_id: Mapped[int | None] = mapped_column(
        ForeignKey("collections.id", ondelete="SET NULL"),
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(200), index=True)
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONValue, default=list, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONValue)
    note: Mapped[str | None] = mapped_column(Text)
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime)
    applied_version: Mapped[int | None] = mapped_column(Integer)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuditLog(TenantScoped, Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_ts", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(200))
    operation: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    target: Mapped[str | None] = mapped_column(String(200))
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONValue)


class ModuleRegistration(Base):
    __tablename__ = "module_registrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("tenants.id"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    manifest: Mapped[dict[str, Any] | None] = mapped_column(JSONValue)
    path: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class ModuleTrust(Base):
    __tablename__ = "module_trusts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("tenants.id"),
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    trusted_by: Mapped[str | None] = mapped_column(String(200))
    trusted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Setting(TenantScoped, Base):
    __tablename__ = "settings"

    tenant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("tenants.id"),
        primary_key=True,
        nullable=False,
        default=DEFAULT_TENANT_ID,
        index=True,
    )
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONValue, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class MigrationJob(TenantScoped, TimestampMixin, Base):
    __tablename__ = "migration_jobs"
    __table_args__ = (
        Index("ix_migration_jobs_collection_status", "collection_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int | None] = mapped_column(
        ForeignKey("collections.id", ondelete="SET NULL"),
        index=True,
    )
    collection_slug: Mapped[str] = mapped_column(String(80), nullable=False)
    operation: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    batch_size: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    actor_type: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(200))
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


@event.listens_for(AuditLog, "before_update")
def _forbid_audit_update(_mapper: object, _connection: object, _target: AuditLog) -> None:
    raise AuditLogImmutableError("Журнал аудита доступен только для добавления записей")


@event.listens_for(AuditLog, "before_delete")
def _forbid_audit_delete(_mapper: object, _connection: object, _target: AuditLog) -> None:
    raise AuditLogImmutableError("Журнал аудита доступен только для добавления записей")

@event.listens_for(Record.__table__, "after_create")
def _create_search_tsv(target: Table, connection: Connection, **_kwargs: Any) -> None:
    del target
    if connection.dialect.name != "postgresql":
        return
    config = resolve_search_config()
    connection.execute(
        text(
            f"ALTER TABLE records ADD COLUMN search_tsv tsvector GENERATED ALWAYS AS "
            f"(to_tsvector('{config}', coalesce(jsonb_path_query_array(data, '$.*')::text, ''))) "
            "STORED",
        ),
    )
    connection.execute(
        text("CREATE INDEX ix_records_search_tsv ON records USING gin (search_tsv)"),
    )


@event.listens_for(AuditLog.__table__, "after_create")
def _create_audit_guard(target: Table, connection: Connection, **_kwargs: Any) -> None:
    del target
    dialect = connection.dialect.name
    if dialect == "postgresql":
        connection.execute(
            text(
                "CREATE OR REPLACE FUNCTION crm_forbid_audit_mutation() RETURNS trigger AS $$ "
                "BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; $$ LANGUAGE plpgsql",
            ),
        )
        connection.execute(
            text(
                "CREATE TRIGGER audit_log_no_update_delete "
                "BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW "
                "EXECUTE FUNCTION crm_forbid_audit_mutation()",
            ),
        )
        connection.execute(
            text(
                "CREATE TRIGGER audit_log_no_truncate "
                "BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT "
                "EXECUTE FUNCTION crm_forbid_audit_mutation()",
            ),
        )
    elif dialect == "sqlite":
        connection.execute(
            text(
                "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END",
            ),
        )
        connection.execute(
            text(
                "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END",
            ),
        )

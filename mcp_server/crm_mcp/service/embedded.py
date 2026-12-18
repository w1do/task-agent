from __future__ import annotations

import asyncio
import base64
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, NoReturn, cast

from crm_core.api import meta as core_meta
from crm_core.config import Settings as CoreSettings
from crm_core.context import AppContext
from crm_core.errors import CrmError, ValidationError, error_body
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import access, records_facade, schema_gen, search_facade
from crm_core.services import aggregations as aggregations_service
from crm_core.services import api_keys as api_keys_service
from crm_core.services import audit as audit_service
from crm_core.services import backup as backup_service
from crm_core.services import catalog as catalog_service
from crm_core.services import collections as collections_service
from crm_core.services import drafts as drafts_service
from crm_core.services import migrations as migrations_service
from crm_core.services import modules as modules_service
from crm_core.services import navigation as navigation_service
from crm_core.services import record_versions as record_versions_service
from crm_core.services import records as records_service
from crm_core.services import settings as settings_service
from crm_core.services import tenants as tenants_service
from crm_core.services import users as users_service
from crm_core.services import versions as versions_service
from crm_core.services import views as views_service
from crm_core.tenancy import set_session_tenant
from crm_domain.attachments import service as crm_attachments_service
from crm_domain.automations import service as crm_automations_service
from crm_domain.contacts import service as crm_contacts_service
from crm_domain.deals import service as crm_deals_service
from crm_domain.dedup import service as crm_dedup_service
from crm_domain.import_export import service as crm_import_service
from crm_domain.pipelines import service as crm_pipelines_service
from crm_domain.reports import service as crm_reports_service
from crm_domain.task_queue import service as crm_queue_service
from crm_domain.tasks import service as crm_tasks_service
from crm_domain.timeline import service as crm_timeline_service
from crm_domain.webhooks import service as crm_webhooks_service
from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..core_client import CoreStatus
from ..errors import dumps, raise_tool_error
from ..version import SUPPORTED_CORE, matches
from .paging import clamp_limit, decode_cursor, next_cursor, slice_local

MIGRATION_STATUSES = frozenset({"pending", "running", "completed", "failed"})


def _core_version() -> str:
    return cast(str, core_meta.__dict__["CORE_VERSION"])


def _api_version() -> str:
    return cast(str, core_meta.__dict__["API_VERSION"])


def _raise_crm_error(exc: CrmError) -> NoReturn:
    code = "forbidden_scope" if exc.code == "FORBIDDEN_SCOPE" else exc.code
    raise ToolError(dumps(error_body(code, exc.message, exc.details, None)))


def _parse_datetime(value: str | None) -> datetime | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(
            "Некорректная дата",
            details={"value": value},
        ) from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(tz=None).replace(tzinfo=None)
    return parsed


class EmbeddedCrmService:
    def __init__(self, settings: Settings, *, ctx: AppContext | None = None) -> None:
        self._settings = settings
        self._ctx = ctx or AppContext.build(CoreSettings())
        self._owns_ctx = ctx is None
        self._prepared = False

    @property
    def mode(self) -> str:
        return "embedded"

    @property
    def core_url(self) -> str:
        return "embedded"

    async def aclose(self) -> None:
        if self._owns_ctx:
            await self._ctx.engine.dispose()

    async def _prepare(self) -> None:
        if self._prepared:
            return
        async with self._ctx.session_factory() as session:
            await modules_service.load_registry(self._ctx, session)
        self._prepared = True

    def _raw_meta(self) -> dict[str, Any]:
        return {
            "core_version": _core_version(),
            "api_version": _api_version(),
            "status": "ok",
        }

    async def _ensure_compatible(self) -> None:
        version = _core_version()
        if not matches(version, SUPPORTED_CORE):
            raise_tool_error(
                "VERSION_MISMATCH",
                f"Версия ядра ЦРМ {version} несовместима с сервером MCP",
                {"core_version": version, "supported_core": SUPPORTED_CORE},
            )

    async def _resolve_principal(self) -> Principal:
        raw_key = self._settings.api_key
        async with self._ctx.session_factory() as session:
            key = (
                await api_keys_service.find_by_raw(session, raw_key)
                if raw_key
                else None
            )
            if key is None and raw_key:
                await api_keys_service.ensure_legacy_key(session, self._ctx.settings)
                key = await api_keys_service.find_by_raw(session, raw_key)
            if key is None:
                raise ToolError(
                    dumps(
                        error_body(
                            "UNAUTHORIZED",
                            "Неверный ключ агента",
                            {"headers": ["X-CRM-Agent-Key", "X-API-Key"]},
                            None,
                        ),
                    ),
                )
            now = utcnow()
            if key.revoked_at is not None or (
                key.expires_at is not None and key.expires_at <= now
            ):
                await audit_service.record_failure(
                    self._ctx,
                    actor=audit_service.Actor(
                        actor_type="agent",
                        actor_id="agent",
                        key_id=key.id,
                        legacy_key=key.legacy,
                    ),
                    operation="auth.agent_key",
                    target=f"api_key:{key.id}",
                    reason="Ключ агента отозван или истёк",
                    details={"code": "UNAUTHORIZED"},
                )
                raise ToolError(
                    dumps(
                        error_body(
                            "UNAUTHORIZED",
                            "Ключ агента отозван или истёк",
                            {"key_id": key.id},
                            None,
                        ),
                    ),
                )
            if self._settings.tenant:
                try:
                    target_tenant = await tenants_service.get_by_slug(
                        session,
                        self._settings.tenant,
                    )
                except CrmError as exc:
                    _raise_crm_error(exc)
                if target_tenant.id != key.tenant_id:
                    await audit_service.record_failure(
                        self._ctx,
                        actor=audit_service.Actor(
                            actor_type="agent",
                            actor_id="agent",
                            key_id=key.id,
                            legacy_key=key.legacy,
                        ),
                        operation="auth.tenant",
                        target=f"tenant:{self._settings.tenant}",
                        reason="Доступ к чужому тенанту запрещён",
                        details={"code": "FORBIDDEN", "tenant": self._settings.tenant},
                    )
                    raise ToolError(
                        dumps(
                            error_body(
                                "FORBIDDEN",
                                "Доступ к чужому тенанту запрещён",
                                {"tenant": self._settings.tenant},
                                None,
                            ),
                        ),
                    )
            key.last_used_at = now
            await session.commit()
            principal = Principal(
                actor_type="agent",
                actor_id="agent",
                is_superadmin=False,
                tenant_id=key.tenant_id,
                scopes=frozenset(key.scopes or []),
                key_id=key.id,
                legacy_key=key.legacy,
            )
        return principal

    async def _authorize(self, principal: Principal, method: str, path: str) -> None:
        required = access.required_scope_for_request(method, path)
        if required is None or principal.has_scope(required):
            return
        await audit_service.record_failure(
            self._ctx,
            actor=principal.actor,
            operation="auth.scope",
            target=path,
            reason="Недостаточно прав ключа агента",
            details={
                "code": "FORBIDDEN_SCOPE",
                "required_scope": required,
                "scopes": sorted(principal.scopes or []),
            },
        )
        raise_tool_error(
            "forbidden_scope",
            "Недостаточно прав ключа агента",
            {
                "required_scope": required,
                "scopes": sorted(principal.scopes or []),
            },
        )

    async def _guard(
        self,
        method: str,
        path: str,
        action: Callable[[AsyncSession, Principal], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        await self._prepare()
        await self._ensure_compatible()
        principal = await self._resolve_principal()
        await self._authorize(principal, method, path)
        try:
            async with self._ctx.session_factory() as session:
                set_session_tenant(session, principal.tenant_id)
                try:
                    return await action(session, principal)
                except CrmError:
                    await session.rollback()
                    raise
        except CrmError as exc:
            _raise_crm_error(exc)

    async def probe(self) -> CoreStatus:
        version = _core_version()
        compatible = matches(version, SUPPORTED_CORE)
        return CoreStatus(
            reachable=True,
            version=version,
            compatible=compatible,
            error=None if compatible else "VERSION_MISMATCH",
            detail=None if compatible else f"Поддерживаемый диапазон ядра: {SUPPORTED_CORE}",
        )

    async def meta(self) -> dict[str, Any]:
        return self._raw_meta()

    async def core_version(self) -> str:
        return str(self._raw_meta()["core_version"])

    async def whoami(self) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del session
            return {
                "actor_type": principal.actor_type,
                "actor_id": principal.actor_id,
                "is_superadmin": principal.is_superadmin,
                "user_id": principal.user_id,
                "email": principal.email,
                "display_name": principal.display_name,
                "scopes": sorted(principal.scopes) if principal.scopes is not None else None,
                "key_id": principal.key_id,
                "legacy_key": principal.legacy_key,
            }

        return await self._guard("GET", "/api/auth/me", action)

    async def get_settings(self) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            return await settings_service.describe(session, self._ctx)

        return await self._guard("GET", "/api/settings", action)

    async def set_auto_mode(self, enabled: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="settings.update")
            previous = await settings_service.get_auto_mode(session, self._ctx)
            await settings_service.set_value(
                session,
                settings_service.AUTO_MODE_KEY,
                bool(enabled),
            )
            audit_service.record(
                session,
                actor=principal.actor,
                operation="settings.update",
                target="settings:auto_mode",
                details={"from": previous, "to": bool(enabled)},
            )
            await session.commit()
            return await settings_service.describe(session, self._ctx)

        return await self._guard("PUT", "/api/settings", action)

    async def get_navigation(self) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await navigation_service.build(session, self._ctx, principal)

        return await self._guard("GET", "/api/navigation", action)

    async def get_catalog(self, *, markdown: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            catalog = await catalog_service.build_catalog(session, self._ctx, principal)
            if markdown:
                return {"markdown": catalog_service.render_markdown(catalog)}
            return {"catalog": catalog}

        return await self._guard("GET", "/api/catalog", action)

    async def list_collections(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collections = await collections_service.list_collections(session, principal)
            items = [
                collections_service.serialize_collection(
                    collection,
                    self._ctx.registry,
                    await access.allowed_fields(session, principal, collection, write=False),
                )
                for collection in collections
            ]
            page, total, bounded, upcoming, _offset = slice_local(
                items,
                cursor=cursor,
                limit=limit,
            )
            return {
                "items": page,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/collections", action)

    async def get_collection_schema(self, slug: str) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="collection.read",
            )
            return collections_service.serialize_collection(
                collection,
                self._ctx.registry,
                await access.allowed_fields(session, principal, collection, write=False),
            )

        return await self._guard("GET", f"/api/collections/{slug}", action)

    async def list_views(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            rows = await views_service.list_views(session, self._ctx, collection, principal)
            items = [views_service.serialize_view(row, collection) for row in rows]
            page, total, bounded, upcoming, _offset = slice_local(
                items,
                cursor=cursor,
                limit=limit,
            )
            return {
                "items": page,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", f"/api/collections/{slug}/views", action)

    async def get_view(self, slug: str, view_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            view = await views_service.get_view(
                session,
                self._ctx,
                collection,
                principal,
                view_id,
            )
            return views_service.serialize_view(view, collection)

        return await self._guard("GET", f"/api/collections/{slug}/views/{view_id}", action)

    async def create_view(
        self,
        slug: str,
        *,
        name: str,
        kind: str,
        config: dict[str, Any] | None,
        shared: bool,
        is_default: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            view = await views_service.create_view(
                session,
                self._ctx,
                collection,
                principal,
                name=name,
                kind=kind,
                config=config,
                shared=shared,
                is_default=is_default,
            )
            return views_service.serialize_view(view, collection)

        return await self._guard("POST", f"/api/collections/{slug}/views", action)

    async def update_view(
        self,
        slug: str,
        view_id: int,
        *,
        name: str | None,
        kind: str | None,
        config: dict[str, Any] | None,
        shared: bool | None,
        is_default: bool | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            view = await views_service.update_view(
                session,
                self._ctx,
                collection,
                principal,
                view_id,
                name=name,
                kind=kind,
                config=config,
                shared=shared,
                is_default=is_default,
            )
            return views_service.serialize_view(view, collection)

        return await self._guard("PATCH", f"/api/collections/{slug}/views/{view_id}", action)

    async def delete_view(self, slug: str, view_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            view = await views_service.delete_view(
                session,
                self._ctx,
                collection,
                principal,
                view_id,
            )
            return views_service.deleted_payload(view, collection)

        return await self._guard("DELETE", f"/api/collections/{slug}/views/{view_id}", action)

    async def list_versions(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="collection.versions",
            )
            rows = await versions_service.list_versions(session, collection)
            items = [versions_service.serialize_version(row) for row in rows]
            page, total, bounded, upcoming, _offset = slice_local(
                items,
                cursor=cursor,
                limit=limit,
            )
            return {
                "items": page,
                "total": total,
                "limit": bounded,
                "current_version": collection.schema_version,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", f"/api/collections/{slug}/versions", action)

    async def rollback_collection(self, slug: str, version: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="collection.rollback",
                target=f"collection:{slug}",
            )
            collection = await collections_service.get_by_slug(session, slug)
            draft = await drafts_service.create_rollback_draft(
                session,
                self._ctx,
                principal,
                collection,
                version,
            )
            preview = (await drafts_service.build_preview(session, self._ctx, draft)).to_dict()
            return {
                "draft": drafts_service.serialize_draft(draft),
                "preview": preview,
            }

        return await self._guard("POST", f"/api/collections/{slug}/rollback", action)

    async def create_draft(
        self,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        base_version: int | None,
        idempotency_key: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="draft.create")
            draft = await drafts_service.create_draft(
                session,
                self._ctx,
                principal,
                operations=operations,
                raw=raw,
                base_version=base_version,
                idempotency_key=idempotency_key,
                note=note,
            )
            return drafts_service.serialize_draft(draft)

        return await self._guard("POST", "/api/drafts", action)

    async def list_drafts(
        self,
        *,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        bounded = clamp_limit(limit)
        offset = decode_cursor(cursor)

        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="draft.list")
            rows = await drafts_service.list_drafts(
                session,
                status=status,
                limit=bounded,
                offset=offset,
            )
            total = await drafts_service.count_drafts(session, status=status)
            items = [drafts_service.serialize_draft(row) for row in rows]
            upcoming = next_cursor(offset, len(items), total) if items else None
            return {
                "items": items,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/drafts", action)

    async def get_draft(self, draft_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="draft.read",
                target=f"draft:{draft_id}",
            )
            draft = await drafts_service.get_draft(session, draft_id)
            return drafts_service.serialize_draft(draft)

        return await self._guard("GET", f"/api/drafts/{draft_id}", action)

    async def preview_draft(self, draft_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="draft.preview",
                target=f"draft:{draft_id}",
            )
            draft, preview = await drafts_service.preview_draft(session, self._ctx, draft_id)
            return {"draft": drafts_service.serialize_draft(draft), "preview": preview}

        return await self._guard("GET", f"/api/drafts/{draft_id}/preview", action)

    async def edit_draft(
        self,
        draft_id: int,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="draft.update",
                target=f"draft:{draft_id}",
            )
            draft = await drafts_service.patch_draft(
                session,
                self._ctx,
                principal,
                draft_id,
                operations=operations,
                raw=raw,
                note=note,
            )
            return drafts_service.serialize_draft(draft)

        return await self._guard("PATCH", f"/api/drafts/{draft_id}", action)

    async def apply_draft(
        self,
        draft_id: int,
        *,
        confirm_destructive: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="draft.apply",
                target=f"draft:{draft_id}",
            )
            draft, result = await drafts_service.apply_draft(
                session,
                self._ctx,
                principal,
                draft_id,
                confirm_destructive=confirm_destructive,
            )
            return {"draft": drafts_service.serialize_draft(draft), "result": result}

        return await self._guard("POST", f"/api/drafts/{draft_id}/apply", action)

    async def reject_draft(self, draft_id: int, *, reason: str | None) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="draft.reject",
                target=f"draft:{draft_id}",
            )
            draft = await drafts_service.reject_draft(
                session,
                self._ctx,
                principal,
                draft_id,
                reason=reason,
            )
            return drafts_service.serialize_draft(draft)

        return await self._guard("POST", f"/api/drafts/{draft_id}/reject", action)

    async def generate_schema(
        self,
        prompt: str,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="schema.generate")
            draft = await schema_gen.generate_draft(
                session,
                self._ctx,
                principal,
                prompt,
                idempotency_key=idempotency_key,
            )
            preview = (await drafts_service.build_preview(session, self._ctx, draft)).to_dict()
            return {"draft": drafts_service.serialize_draft(draft), "preview": preview}

        return await self._guard("POST", "/api/schema/generate", action)

    async def create_record(
        self,
        slug: str,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.create",
            )
            return await records_facade.create_record(
                session,
                self._ctx,
                collection,
                data,
                principal,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/collections/{slug}/records", action)

    async def update_record(
        self,
        slug: str,
        record_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.update",
            )
            return await records_facade.update_record(
                session,
                self._ctx,
                collection,
                record_id,
                data,
                principal,
                partial=True,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/collections/{slug}/records/{record_id}", action)

    async def delete_record(self, slug: str, record_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.delete",
            )
            return await records_facade.delete_record(
                session,
                self._ctx,
                collection,
                record_id,
                principal,
            )

        return await self._guard("DELETE", f"/api/collections/{slug}/records/{record_id}", action)

    async def bulk_create_records(
        self,
        slug: str,
        records: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.create",
            )
            return await records_facade.bulk_create_records(
                session,
                self._ctx,
                collection,
                records,
                principal,
                mode=mode,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/collections/{slug}/records/bulk-create", action)

    async def bulk_update_records(
        self,
        slug: str,
        items: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.update",
            )
            return await records_facade.bulk_update_records(
                session,
                self._ctx,
                collection,
                items,
                principal,
                mode=mode,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/collections/{slug}/records/bulk-update", action)

    async def bulk_delete_records(
        self,
        slug: str,
        record_ids: list[int],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.delete",
            )
            return await records_facade.bulk_delete_records(
                session,
                self._ctx,
                collection,
                record_ids,
                principal,
                mode=mode,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "DELETE",
            f"/api/collections/{slug}/records/bulk-delete",
            action,
        )

    async def list_records(
        self,
        slug: str,
        *,
        filters: list[str] | None,
        q: str | None,
        sort: str | None,
        cursor: str | None,
        limit: int,
        trash: bool,
        expand: list[str] | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.list",
            )
            rows, total, upcoming = await records_service.list_records(
                session,
                self._ctx.registry,
                collection,
                filters=filters,
                query=q,
                sort=sort,
                cursor=cursor,
                limit=clamp_limit(limit),
                offset=0,
                trash=trash,
                ctx=self._ctx,
                principal=principal,
            )
            items = await records_service.serialize_records(
                session,
                self._ctx,
                collection,
                rows,
                include=expand,
                principal=principal,
            )
            return {
                "items": items,
                "total": total,
                "limit": min(clamp_limit(limit), records_service.MAX_LIMIT),
                "next_cursor": upcoming,
            }

        method = "GET"
        return await self._guard(method, f"/api/collections/{slug}/records", action)

    async def get_record(
        self,
        slug: str,
        record_id: int,
        *,
        expand: list[str] | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.read",
            )
            record = await records_service.get_record(session, collection, record_id)
            await access.ensure_record_allowed(
                session,
                self._ctx,
                principal,
                collection,
                record,
                operation="record.read",
            )
            items = await records_service.serialize_records(
                session,
                self._ctx,
                collection,
                [record],
                include=expand,
                principal=principal,
            )
            return items[0]

        return await self._guard(
            "GET",
            f"/api/collections/{slug}/records/{record_id}",
            action,
        )

    async def restore_record(self, slug: str, record_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.restore",
            )
            record = await records_service.get_record(
                session,
                collection,
                record_id,
                include_deleted=True,
            )
            await access.ensure_record_allowed(
                session,
                self._ctx,
                principal,
                collection,
                record,
                operation="record.restore",
                write=True,
            )
            restored = await records_service.restore_record(
                session,
                self._ctx,
                collection,
                record_id,
                principal,
            )
            return (
                await records_service.serialize_records(
                    session,
                    self._ctx,
                    collection,
                    [restored],
                    principal=principal,
                )
            )[0]

        return await self._guard(
            "POST",
            f"/api/collections/{slug}/records/{record_id}/restore",
            action,
        )

    async def purge_record(
        self,
        slug: str,
        record_id: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_manage(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.purge",
            )
            record = await records_service.get_record(
                session,
                collection,
                record_id,
                include_deleted=True,
            )
            await access.ensure_record_allowed(
                session,
                self._ctx,
                principal,
                collection,
                record,
                operation="record.purge",
                write=True,
            )
            await records_service.purge_record(
                session,
                collection,
                record_id,
                principal,
                confirm=confirm,
            )
            return {"purged": True, "slug": slug, "record_id": record_id}

        return await self._guard(
            "DELETE",
            f"/api/collections/{slug}/records/{record_id}/purge",
            action,
        )

    async def record_versions(
        self,
        slug: str,
        record_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.versions",
            )
            record, rows = await records_service.list_record_versions(
                session,
                collection,
                record_id,
            )
            await access.ensure_record_allowed(
                session,
                self._ctx,
                principal,
                collection,
                record,
                operation="record.versions",
            )
            allowed_read = await access.allowed_fields(session, principal, collection, write=False)
            full_items: list[dict[str, Any]] = []
            for row in rows:
                item = record_versions_service.serialize_version(row)
                if allowed_read is not None:
                    for key in ("before", "after"):
                        value = item.get(key)
                        if isinstance(value, dict):
                            item[key] = {
                                field_key: field_value
                                for field_key, field_value in value.items()
                                if field_key in allowed_read
                            }
                full_items.append(item)
            page, total, bounded, upcoming, _offset = slice_local(
                full_items,
                cursor=cursor,
                limit=limit,
            )
            latest = full_items[0]["version"] if full_items else 0
            return {
                "record_id": record.id,
                "collection": collection.slug,
                "items": page,
                "total": total,
                "limit": bounded,
                "current_version": latest,
                "next_cursor": upcoming,
            }

        return await self._guard(
            "GET",
            f"/api/collections/{slug}/records/{record_id}/versions",
            action,
        )

    async def rollback_record_version(
        self,
        slug: str,
        record_id: int,
        version: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_write(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.rollback",
            )
            record = await records_service.get_record(session, collection, record_id)
            await access.ensure_record_allowed(
                session,
                self._ctx,
                principal,
                collection,
                record,
                operation="record.rollback",
                write=True,
            )
            rolled = await records_service.rollback_record_version(
                session,
                self._ctx,
                collection,
                record_id,
                version,
                principal,
                confirm=confirm,
            )
            return (
                await records_service.serialize_records(
                    session,
                    self._ctx,
                    collection,
                    [rolled],
                    principal=principal,
                )
            )[0]

        return await self._guard(
            "POST",
            f"/api/collections/{slug}/records/{record_id}/versions/{version}/rollback",
            action,
        )

    async def aggregate_records(
        self,
        slug: str,
        *,
        metrics: list[str] | None,
        group_by: str | None,
        bucket: str | None,
        filters: list[str] | None,
        q: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            collection = await collections_service.get_by_slug(session, slug)
            await access.require_read(
                session,
                self._ctx,
                principal,
                collection,
                operation="record.aggregate",
            )
            return await aggregations_service.aggregate_records(
                session,
                self._ctx.registry,
                collection,
                metrics=metrics,
                group_by=group_by,
                bucket=bucket,
                filters=filters,
                query=q,
                ctx=self._ctx,
                principal=principal,
            )

        return await self._guard("GET", f"/api/collections/{slug}/aggregate", action)

    async def search_records(
        self,
        query: str,
        *,
        collections: list[str] | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await search_facade.search_records(
                session,
                self._ctx,
                principal,
                query=query,
                collections=collections,
                limit=limit,
                cursor=cursor,
            )

        return await self._guard("GET", "/api/search", action)

    async def list_migrations(
        self,
        *,
        status: str | None,
        collection: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        bounded = clamp_limit(limit)
        offset = decode_cursor(cursor)

        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="migration.list")
            if status is not None and status not in MIGRATION_STATUSES:
                raise ValidationError(
                    f"Неизвестный статус миграции «{status}»",
                    details={"status": status, "available": sorted(MIGRATION_STATUSES)},
                )
            rows, total = await migrations_service.list_jobs(
                session,
                status=status,
                collection_slug=collection,
                limit=bounded,
                offset=offset,
            )
            items = [migrations_service.serialize_job(job) for job in rows]
            upcoming = next_cursor(offset, len(items), total) if items else None
            return {
                "items": items,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/migrations", action)

    async def list_modules(self) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del session
            await access.require_superadmin(self._ctx, principal, operation="module.list")
            return modules_service.list_payload(self._ctx.registry)

        return await self._guard("GET", "/api/modules", action)

    async def rescan_modules(self, *, confirm: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="module.rescan")
            rows = await modules_service.rescan(self._ctx, session, confirm=confirm)
            audit_service.record(
                session,
                actor=principal.actor,
                operation="module.rescan",
                target="modules",
                details={
                    "total": len(rows),
                    "active": [row.name for row in rows if row.status == "active"],
                    "rejected": [row.name for row in rows if row.status != "active"],
                    "untrusted_changed": [
                        row.name for row in rows if row.status == "untrusted_changed"
                    ],
                },
            )
            await session.commit()
            return {
                "rescanned": len(rows),
                "modules": modules_service.list_payload(self._ctx.registry)["modules"],
            }

        return await self._guard("POST", "/api/modules/rescan", action)

    async def register_module(self, name: str, *, confirm: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="module.register",
                target=f"module:{name}",
            )
            module = await modules_service.register_one(
                self._ctx,
                session,
                name,
                confirm=confirm,
            )
            audit_service.record(
                session,
                actor=principal.actor,
                operation="module.register",
                target=f"module:{name}",
                details={"version": module.get("version"), "status": module.get("status")},
            )
            await session.commit()
            return module

        return await self._guard("POST", f"/api/modules/{name}/register", action)

    async def trust_module(self, name: str, *, confirm: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="module.trust",
                target=f"module:{name}",
            )
            module = await modules_service.trust_module(
                self._ctx,
                session,
                name,
                confirm=confirm,
                trusted_by=principal.actor_id,
            )
            audit_service.record(
                session,
                actor=principal.actor,
                operation="module.trust",
                target=f"module:{name}",
                details={"sha256": module.get("sha256"), "status": module.get("status")},
            )
            await session.commit()
            return module

        return await self._guard("POST", f"/api/modules/{name}/trust", action)

    async def list_users(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="user.list")
            rows = await users_service.list_users(session)
            items = [
                await users_service.serialize_user(session, row)
                for row in rows
            ]
            page, total, bounded, upcoming, _offset = slice_local(
                items,
                cursor=cursor,
                limit=limit,
            )
            return {
                "items": page,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/users", action)

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
        is_superadmin: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="user.create")
            user = await users_service.create_user(
                session,
                self._ctx.settings,
                email=email,
                password=password,
                display_name=display_name,
                is_superadmin=is_superadmin,
            )
            audit_service.record(
                session,
                actor=principal.actor,
                operation="user.create",
                target=f"user:{user.email}",
                details={"is_superadmin": user.is_superadmin},
            )
            await session.commit()
            await session.refresh(user)
            fresh = await users_service.get_user(session, user.id)
            return await users_service.serialize_user(session, fresh)

        return await self._guard("POST", "/api/users", action)

    async def grant_access(
        self,
        *,
        collection: str,
        user_id: int,
        can_read: bool,
        can_write: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="permission.set",
                target=f"user:{user_id}",
            )
            user = await users_service.get_user(session, user_id)
            target = await collections_service.get_by_slug(session, collection)
            await users_service.set_permission(
                session,
                user=user,
                collection=target,
                can_read=can_read,
                can_write=can_write,
                field_read_allow=None,
                field_read_deny=[],
                field_write_allow=None,
                field_write_deny=[],
                row_rules=[],
                update_field_rights=False,
            )
            audit_service.record(
                session,
                actor=principal.actor,
                operation="permission.set",
                target=f"user:{user.email}:collection:{target.slug}",
                details={
                    "can_read": can_read,
                    "can_write": can_write,
                    "field_rights_updated": False,
                },
            )
            await session.commit()
            await session.refresh(user)
            return await users_service.serialize_user(session, user)

        return await self._guard(
            "PUT",
            f"/api/users/{user_id}/permissions",
            action,
        )

    async def revoke_access(self, *, collection: str, user_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="permission.revoke",
                target=f"user:{user_id}",
            )
            user = await users_service.get_user(session, user_id)
            target = await collections_service.get_by_slug(session, collection)
            await users_service.revoke_permission(session, user=user, collection=target)
            audit_service.record(
                session,
                actor=principal.actor,
                operation="permission.revoke",
                target=f"user:{user.email}:collection:{target.slug}",
            )
            await session.commit()
            return {"revoked": True, "user_id": user_id, "collection": collection}

        return await self._guard(
            "DELETE",
            f"/api/users/{user_id}/permissions/{collection}",
            action,
        )

    async def get_audit_log(
        self,
        *,
        actor_type: str | None,
        actor_id: str | None,
        operation: str | None,
        result: str | None,
        target: str | None,
        since: str | None,
        until: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        bounded = clamp_limit(limit)
        offset = decode_cursor(cursor)
        since_value = _parse_datetime(since)
        until_value = _parse_datetime(until)

        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(self._ctx, principal, operation="audit.list")
            rows, total = await audit_service.list_entries(
                session,
                limit=bounded,
                offset=offset,
                actor_type=actor_type,
                actor_id=actor_id,
                operation=operation,
                result=result,
                target=target,
                since=since_value,
                until=until_value,
            )
            items = [audit_service.serialize_entry(row) for row in rows]
            upcoming = next_cursor(offset, len(items), total) if items else None
            return {
                "items": items,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/audit", action)

    async def backup_list(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del session
            await access.require_superadmin(self._ctx, principal, operation="backup.list")
            backups = await asyncio.to_thread(backup_service.list_backups, self._ctx.settings)
            items = [item.to_dict() for item in backups]
            page, total, bounded, upcoming, _offset = slice_local(
                items,
                cursor=cursor,
                limit=limit,
            )
            return {
                "items": page,
                "total": total,
                "limit": bounded,
                "next_cursor": upcoming,
            }

        return await self._guard("GET", "/api/backups", action)

    async def backup_create(self) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del session
            await access.require_superadmin(self._ctx, principal, operation="backup.create")
            info = await asyncio.to_thread(
                backup_service.create_backup,
                self._ctx.settings,
                actor=principal.actor,
            )
            return info.to_dict()

        return await self._guard("POST", "/api/backups", action)

    async def backup_verify(self, backup_id: str) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="backup.verify",
                target=f"backup:{backup_id}",
            )
            try:
                result = await asyncio.to_thread(
                    backup_service.verify_backup,
                    self._ctx.settings,
                    backup_id,
                )
            except CrmError as exc:
                await audit_service.record_failure(
                    self._ctx,
                    actor=principal.actor,
                    operation="backup.verify",
                    target=f"backup:{backup_id}",
                    reason=exc.message,
                    details={"code": exc.code, "details": exc.details},
                )
                raise
            audit_service.record(
                session,
                actor=principal.actor,
                operation="backup.verify",
                target=f"backup:{backup_id}",
                details={"ok": result.get("ok")},
            )
            await session.commit()
            return result

        return await self._guard("POST", f"/api/backups/{backup_id}/verify", action)

    async def backup_restore(self, backup_id: str, *, confirm: bool) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            await access.require_superadmin(
                self._ctx,
                principal,
                operation="backup.restore",
                target=f"backup:{backup_id}",
            )
            await session.rollback()
            await session.close()
            try:
                info = await asyncio.to_thread(
                    backup_service.restore_backup,
                    self._ctx.settings,
                    backup_id,
                    confirm=confirm,
                    actor=principal.actor,
                )
            except CrmError as exc:
                await audit_service.record_failure(
                    self._ctx,
                    actor=principal.actor,
                    operation="backup.restore",
                    target=f"backup:{backup_id}",
                    reason=exc.message,
                    details={"code": exc.code, "details": exc.details},
                )
                raise
            finally:
                await self._ctx.engine.dispose()
            return info.to_dict()

        return await self._guard("POST", f"/api/backups/{backup_id}/restore", action)

    async def list_contacts(
        self,
        *,
        q: str | None,
        company_id: int | None,
        owner: str | None,
        tag: str | None,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.list_contacts(
                session,
                self._ctx,
                principal,
                q=q,
                company_id=company_id,
                owner=owner,
                tag=tag,
                trash=trash,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/contacts", action)

    async def get_contact(self, contact_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            contact = await crm_contacts_service.get_contact(session, contact_id)
            return crm_contacts_service.serialize_contact(contact)

        return await self._guard("GET", f"/api/crm/contacts/{contact_id}", action)

    async def create_contact(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.create_contact(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/contacts", action)

    async def update_contact(
        self,
        contact_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.update_contact(
                session,
                self._ctx,
                principal,
                contact_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/contacts/{contact_id}", action)

    async def delete_contact(self, contact_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.delete_contact(
                session,
                self._ctx,
                principal,
                contact_id,
            )

        return await self._guard("DELETE", f"/api/crm/contacts/{contact_id}", action)

    async def restore_contact(self, contact_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.restore_contact(
                session,
                self._ctx,
                principal,
                contact_id,
            )

        return await self._guard("POST", f"/api/crm/contacts/{contact_id}/restore", action)

    async def list_companies(
        self,
        *,
        q: str | None,
        owner: str | None,
        tag: str | None,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.list_companies(
                session,
                self._ctx,
                principal,
                q=q,
                owner=owner,
                tag=tag,
                trash=trash,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/companies", action)

    async def get_company(self, company_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            company = await crm_contacts_service.get_company(session, company_id)
            return crm_contacts_service.serialize_company(company)

        return await self._guard("GET", f"/api/crm/companies/{company_id}", action)

    async def create_company(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.create_company(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/companies", action)

    async def update_company(
        self,
        company_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.update_company(
                session,
                self._ctx,
                principal,
                company_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/companies/{company_id}", action)

    async def delete_company(self, company_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.delete_company(
                session,
                self._ctx,
                principal,
                company_id,
            )

        return await self._guard("DELETE", f"/api/crm/companies/{company_id}", action)

    async def restore_company(self, company_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_contacts_service.restore_company(
                session,
                self._ctx,
                principal,
                company_id,
            )

        return await self._guard("POST", f"/api/crm/companies/{company_id}/restore", action)

    async def list_pipelines(
        self,
        *,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.list_pipelines(
                session,
                self._ctx,
                principal,
                cursor=cursor,
                limit=limit,
                trash=trash,
            )

        return await self._guard("GET", "/api/crm/pipelines", action)

    async def get_pipeline(self, pipeline_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            pipeline = await crm_pipelines_service.get_pipeline(session, pipeline_id)
            return crm_pipelines_service.serialize_pipeline(pipeline)

        return await self._guard("GET", f"/api/crm/pipelines/{pipeline_id}", action)

    async def create_pipeline(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.create_pipeline(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/pipelines", action)

    async def update_pipeline(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.update_pipeline(
                session,
                self._ctx,
                principal,
                pipeline_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/pipelines/{pipeline_id}", action)

    async def delete_pipeline(self, pipeline_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.delete_pipeline(
                session,
                self._ctx,
                principal,
                pipeline_id,
            )

        return await self._guard("DELETE", f"/api/crm/pipelines/{pipeline_id}", action)

    async def create_pipeline_stage(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.create_stage(
                session,
                self._ctx,
                principal,
                pipeline_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/crm/pipelines/{pipeline_id}/stages", action)

    async def update_pipeline_stage(
        self,
        pipeline_id: int,
        stage_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.update_stage(
                session,
                self._ctx,
                principal,
                stage_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "PATCH",
            f"/api/crm/pipelines/{pipeline_id}/stages/{stage_id}",
            action,
        )

    async def delete_pipeline_stage(self, pipeline_id: int, stage_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_pipelines_service.delete_stage(
                session,
                self._ctx,
                principal,
                stage_id,
            )

        return await self._guard(
            "DELETE",
            f"/api/crm/pipelines/{pipeline_id}/stages/{stage_id}",
            action,
        )

    async def list_deals(
        self,
        *,
        q: str | None,
        pipeline_id: int | None,
        stage_id: int | None,
        contact_id: int | None,
        company_id: int | None,
        owner: str | None,
        status: str | None,
        tag: str | None,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.list_deals(
                session,
                self._ctx,
                principal,
                q=q,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                contact_id=contact_id,
                company_id=company_id,
                owner=owner,
                status=status,
                tag=tag,
                trash=trash,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/deals", action)

    async def get_deal(self, deal_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            deal = await crm_deals_service.get_deal(session, deal_id)
            return crm_deals_service.serialize_deal(deal)

        return await self._guard("GET", f"/api/crm/deals/{deal_id}", action)

    async def create_deal(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.create_deal(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/deals", action)

    async def update_deal(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.update_deal(
                session,
                self._ctx,
                principal,
                deal_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/deals/{deal_id}", action)

    async def delete_deal(self, deal_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.delete_deal(
                session,
                self._ctx,
                principal,
                deal_id,
            )

        return await self._guard("DELETE", f"/api/crm/deals/{deal_id}", action)

    async def restore_deal(self, deal_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.restore_deal(
                session,
                self._ctx,
                principal,
                deal_id,
            )

        return await self._guard("POST", f"/api/crm/deals/{deal_id}/restore", action)

    async def change_deal_stage(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.change_deal_stage(
                session,
                self._ctx,
                principal,
                deal_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/crm/deals/{deal_id}/stage", action)

    async def deal_stage_history(
        self,
        deal_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.deal_stage_history(
                session,
                self._ctx,
                principal,
                deal_id,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", f"/api/crm/deals/{deal_id}/stage-history", action)

    async def aggregate_deals(
        self,
        *,
        pipeline_id: int | None,
        stage_id: int | None,
        owner: str | None,
        status: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_deals_service.aggregate_deals(
                session,
                self._ctx,
                principal,
                pipeline_id=pipeline_id,
                stage_id=stage_id,
                owner=owner,
                status=status,
            )

        return await self._guard("GET", "/api/crm/deals/aggregate", action)

    async def list_tasks(
        self,
        *,
        view: str | None,
        assignee: str | None,
        status: str | None,
        priority: str | None,
        contact_id: int | None,
        company_id: int | None,
        deal_id: int | None,
        q: str | None,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.list_tasks(
                session,
                self._ctx,
                principal,
                view=view,
                assignee=assignee,
                status=status,
                priority=priority,
                contact_id=contact_id,
                company_id=company_id,
                deal_id=deal_id,
                q=q,
                trash=trash,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/tasks", action)

    async def get_task(self, task_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            task = await crm_tasks_service.get_task(session, task_id)
            return crm_tasks_service.serialize_task(task)

        return await self._guard("GET", f"/api/crm/tasks/{task_id}", action)

    async def create_task(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.create_task(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/tasks", action)

    async def update_task(
        self,
        task_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.update_task(
                session,
                self._ctx,
                principal,
                task_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/tasks/{task_id}", action)

    async def delete_task(self, task_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.delete_task(
                session,
                self._ctx,
                principal,
                task_id,
            )

        return await self._guard("DELETE", f"/api/crm/tasks/{task_id}", action)

    async def restore_task(self, task_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.restore_task(
                session,
                self._ctx,
                principal,
                task_id,
            )

        return await self._guard("POST", f"/api/crm/tasks/{task_id}/restore", action)

    async def list_reminders(
        self,
        *,
        task_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.list_reminders(
                session,
                self._ctx,
                principal,
                task_id=task_id,
                status=status,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/reminders", action)

    async def create_reminder(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.create_reminder(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/reminders", action)

    async def delete_reminder(self, reminder_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_tasks_service.delete_reminder(
                session,
                self._ctx,
                principal,
                reminder_id,
            )

        return await self._guard("DELETE", f"/api/crm/reminders/{reminder_id}", action)

    async def list_timeline(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.list_timeline(
                session,
                self._ctx,
                principal,
                entity_type,
                entity_id,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard(
            "GET",
            f"/api/crm/timeline/{entity_type}/{entity_id}",
            action,
        )

    async def add_activity(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.add_activity(
                session,
                self._ctx,
                principal,
                entity_type,
                entity_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "POST",
            f"/api/crm/timeline/{entity_type}/{entity_id}/activities",
            action,
        )

    async def list_comments(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.list_comments(
                session,
                self._ctx,
                principal,
                entity_type,
                entity_id,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard(
            "GET",
            f"/api/crm/timeline/{entity_type}/{entity_id}/comments",
            action,
        )

    async def add_comment(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.add_comment(
                session,
                self._ctx,
                principal,
                entity_type,
                entity_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "POST",
            f"/api/crm/timeline/{entity_type}/{entity_id}/comments",
            action,
        )

    async def list_notifications(
        self,
        *,
        recipient: str | None,
        unread: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.list_notifications(
                session,
                self._ctx,
                principal,
                recipient=recipient,
                unread_only=unread,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/notifications", action)

    async def mark_notification_read(
        self,
        notification_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_timeline_service.mark_notification_read(
                session,
                self._ctx,
                principal,
                notification_id,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "POST",
            f"/api/crm/notifications/{notification_id}/read",
            action,
        )

    async def list_jobs(
        self,
        *,
        status: str | None,
        kind: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            del principal
            return await crm_queue_service.overview(
                session,
                status=status,
                kind=kind,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/jobs", action)

    async def retry_job(
        self,
        job_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_queue_service.retry_job(
                session,
                self._ctx,
                principal,
                job_id,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", f"/api/jobs/{job_id}/retry", action)

    async def upload_attachment(
        self,
        *,
        entity_type: str,
        entity_id: int,
        filename: str,
        content_type: str | None,
        content_base64: str,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            data = base64.b64decode(content_base64, validate=True)
            return await crm_attachments_service.upload_attachment(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                entity_id=entity_id,
                filename=filename,
                content_type=content_type,
                data=data,
            )

        return await self._guard("POST", "/api/crm/attachments/base64", action)

    async def list_attachments(
        self,
        *,
        entity_type: str,
        entity_id: int,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_attachments_service.list_attachments(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                entity_id=entity_id,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/attachments", action)

    async def delete_attachment(self, attachment_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_attachments_service.delete_attachment(
                session,
                self._ctx,
                principal,
                attachment_id,
            )

        return await self._guard("DELETE", f"/api/crm/attachments/{attachment_id}", action)

    async def create_attachment_download_link(self, attachment_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_attachments_service.create_download_link(
                session,
                self._ctx,
                principal,
                attachment_id,
            )

        return await self._guard(
            "POST",
            f"/api/crm/attachments/{attachment_id}/download-link",
            action,
        )

    async def import_start(
        self,
        *,
        entity_type: str,
        filename: str,
        content_base64: str,
        mapping: dict[str, Any],
        mode: str | None,
        upsert_key: str | None,
        dry_run: bool,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            data = base64.b64decode(content_base64, validate=True)
            options: dict[str, Any] = {"dry_run": dry_run}
            if mode is not None:
                options["mode"] = mode
            if upsert_key is not None:
                options["upsert_key"] = upsert_key
            return await crm_import_service.start_import(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                filename=filename,
                data=data,
                mapping=mapping,
                options=options,
            )

        return await self._guard("POST", "/api/crm/imports/base64", action)

    async def import_status(self, import_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_import_service.import_status(
                session,
                self._ctx,
                principal,
                import_id,
            )

        return await self._guard("GET", f"/api/crm/imports/{import_id}", action)

    async def export(
        self,
        *,
        entity_type: str,
        export_format: str,
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_import_service.export_records(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                export_format=export_format,
                filters=dict(filters or {}),
            )

        return await self._guard("GET", "/api/crm/export", action)

    async def find_duplicates(
        self,
        *,
        entity_type: str,
        threshold: float,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_dedup_service.find_duplicates(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                threshold=threshold,
            )

        return await self._guard("GET", "/api/crm/duplicates", action)

    async def merge_duplicates(
        self,
        *,
        entity_type: str,
        primary_id: int,
        duplicate_id: int,
        field_rules: dict[str, Any] | None,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_dedup_service.merge_duplicates(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                primary_id=primary_id,
                duplicate_id=duplicate_id,
                field_rules=field_rules,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/duplicates/merge", action)

    async def list_merges(
        self,
        *,
        entity_type: str | None,
        entity_id: int | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_dedup_service.list_merges(
                session,
                self._ctx,
                principal,
                entity_type=entity_type,
                entity_id=entity_id,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/merges", action)

    async def list_webhooks(
        self,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.list_subscriptions(
                session,
                self._ctx,
                principal,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/webhooks", action)

    async def get_webhook(self, webhook_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.get_subscription_payload(
                session,
                self._ctx,
                principal,
                webhook_id,
            )

        return await self._guard("GET", f"/api/crm/webhooks/{webhook_id}", action)

    async def create_webhook(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.create_subscription(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/webhooks", action)

    async def update_webhook(
        self,
        webhook_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.update_subscription(
                session,
                self._ctx,
                principal,
                webhook_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/webhooks/{webhook_id}", action)

    async def delete_webhook(self, webhook_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.delete_subscription(
                session,
                self._ctx,
                principal,
                webhook_id,
            )

        return await self._guard("DELETE", f"/api/crm/webhooks/{webhook_id}", action)

    async def list_webhook_deliveries(
        self,
        *,
        subscription_id: int | None,
        event_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.list_deliveries(
                session,
                self._ctx,
                principal,
                subscription_id=subscription_id,
                event_id=event_id,
                status=status,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/webhook-deliveries", action)

    async def retry_webhook_delivery(
        self,
        delivery_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_webhooks_service.retry_delivery(
                session,
                self._ctx,
                principal,
                delivery_id,
                idempotency_key=idempotency_key,
            )

        return await self._guard(
            "POST",
            f"/api/crm/webhook-deliveries/{delivery_id}/retry",
            action,
        )

    async def list_automations(
        self,
        *,
        trigger_event: str | None,
        enabled: bool | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.list_automations(
                session,
                self._ctx,
                principal,
                trigger_event=trigger_event,
                enabled=enabled,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/automations", action)

    async def get_automation(self, automation_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.get_automation_payload(
                session,
                self._ctx,
                principal,
                automation_id,
            )

        return await self._guard("GET", f"/api/crm/automations/{automation_id}", action)

    async def create_automation(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.create_automation(
                session,
                self._ctx,
                principal,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("POST", "/api/crm/automations", action)

    async def update_automation(
        self,
        automation_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.update_automation(
                session,
                self._ctx,
                principal,
                automation_id,
                data,
                idempotency_key=idempotency_key,
            )

        return await self._guard("PATCH", f"/api/crm/automations/{automation_id}", action)

    async def delete_automation(self, automation_id: int) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.delete_automation(
                session,
                self._ctx,
                principal,
                automation_id,
            )

        return await self._guard("DELETE", f"/api/crm/automations/{automation_id}", action)

    async def list_automation_runs(
        self,
        *,
        automation_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_automations_service.list_automation_runs(
                session,
                self._ctx,
                principal,
                automation_id=automation_id,
                status=status,
                cursor=cursor,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/automation-runs", action)

    async def report_funnel(
        self,
        *,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_reports_service.funnel_report(
                session,
                self._ctx,
                principal,
                pipeline_id=pipeline_id,
                owner=owner,
                date_from=date_from,
                date_to=date_to,
            )

        return await self._guard("GET", "/api/crm/reports/funnel", action)

    async def report_conversion(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_reports_service.conversion_report(
                session,
                self._ctx,
                principal,
                bucket=bucket,
                pipeline_id=pipeline_id,
                owner=owner,
                date_from=date_from,
                date_to=date_to,
            )

        return await self._guard("GET", "/api/crm/reports/conversion", action)

    async def report_revenue(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_reports_service.revenue_report(
                session,
                self._ctx,
                principal,
                bucket=bucket,
                pipeline_id=pipeline_id,
                owner=owner,
                date_from=date_from,
                date_to=date_to,
            )

        return await self._guard("GET", "/api/crm/reports/revenue", action)

    async def report_managers(
        self,
        *,
        pipeline_id: int | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_reports_service.managers_report(
                session,
                self._ctx,
                principal,
                pipeline_id=pipeline_id,
                date_from=date_from,
                date_to=date_to,
            )

        return await self._guard("GET", "/api/crm/reports/managers", action)

    async def report_overdue_tasks(
        self,
        *,
        assignee: str | None,
        limit: int,
    ) -> dict[str, Any]:
        async def action(session: AsyncSession, principal: Principal) -> dict[str, Any]:
            return await crm_reports_service.overdue_tasks_report(
                session,
                self._ctx,
                principal,
                assignee=assignee,
                limit=limit,
            )

        return await self._guard("GET", "/api/crm/reports/overdue-tasks", action)

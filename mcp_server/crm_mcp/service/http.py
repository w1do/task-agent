from __future__ import annotations

import base64
from typing import Any

from ..core_client import CoreClient, CoreStatus
from .paging import clamp_limit, decode_cursor, next_cursor, slice_local


def _compact(**values: Any) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def _idempotency(key: str | None) -> dict[str, str] | None:
    return {"Idempotency-Key": key} if key else None


class HttpCrmService:
    def __init__(self, client: CoreClient) -> None:
        self._client = client

    @property
    def mode(self) -> str:
        return "http"

    @property
    def core_url(self) -> str:
        return self._client.base_url

    async def aclose(self) -> None:
        await self._client.aclose()

    async def probe(self) -> CoreStatus:
        return await self._client.probe()

    async def meta(self) -> dict[str, Any]:
        return await self._client.meta()

    async def core_version(self) -> str:
        return await self._client.core_version()

    async def whoami(self) -> dict[str, Any]:
        return await self._client.request("GET", "/api/auth/me")

    async def get_settings(self) -> dict[str, Any]:
        return await self._client.request("GET", "/api/settings")

    async def set_auto_mode(self, enabled: bool) -> dict[str, Any]:
        return await self._client.request(
            "PUT",
            "/api/settings",
            json={"auto_mode": enabled},
        )

    async def get_navigation(self) -> dict[str, Any]:
        return await self._client.request("GET", "/api/navigation")

    async def get_catalog(self, *, markdown: bool) -> dict[str, Any]:
        if markdown:
            text = await self._client.request("GET", "/api/catalog.md", expect="text")
            return {"markdown": text}
        return {"catalog": await self._client.request("GET", "/api/catalog")}

    async def list_collections(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        payload = await self._client.request("GET", "/api/collections")
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {
            "items": page,
            "total": total,
            "limit": bounded,
            "next_cursor": upcoming,
        }

    async def get_collection_schema(self, slug: str) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/collections/{slug}")

    async def list_views(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        payload = await self._client.request("GET", f"/api/collections/{slug}/views")
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {
            "items": page,
            "total": total,
            "limit": bounded,
            "next_cursor": upcoming,
        }

    async def get_view(self, slug: str, view_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/collections/{slug}/views/{view_id}")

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
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/views",
            json=_compact(
                name=name,
                kind=kind,
                config=config,
                shared=shared,
                is_default=is_default,
            ),
        )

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
        return await self._client.request(
            "PATCH",
            f"/api/collections/{slug}/views/{view_id}",
            json=_compact(
                name=name,
                kind=kind,
                config=config,
                shared=shared,
                is_default=is_default,
            ),
        )

    async def delete_view(self, slug: str, view_id: int) -> dict[str, Any]:
        return await self._client.request("DELETE", f"/api/collections/{slug}/views/{view_id}")

    async def list_versions(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        payload = await self._client.request("GET", f"/api/collections/{slug}/versions")
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {
            "items": page,
            "total": total,
            "limit": bounded,
            "current_version": payload.get("current_version"),
            "next_cursor": upcoming,
        }

    async def rollback_collection(self, slug: str, version: int) -> dict[str, Any]:
        payload = await self._client.request(
            "POST",
            f"/api/collections/{slug}/rollback",
            json={"version": version},
        )
        return {"draft": payload.get("draft", {}), "preview": payload.get("preview")}

    async def create_draft(
        self,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        base_version: int | None,
        idempotency_key: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        body = _compact(
            operations=operations,
            raw=raw,
            base_version=base_version,
            idempotency_key=idempotency_key,
            note=note,
        )
        return await self._client.request("POST", "/api/drafts", json=body)

    async def list_drafts(
        self,
        *,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        bounded = clamp_limit(limit)
        offset = decode_cursor(cursor)
        params = _compact(status=status)
        params.update({"limit": bounded, "offset": offset})
        payload = await self._client.request("GET", "/api/drafts", params=params)
        items = list(payload.get("items", []))
        total = int(payload.get("total", len(items)))
        upcoming = next_cursor(offset, len(items), total) if items else None
        return {"items": items, "total": total, "limit": bounded, "next_cursor": upcoming}

    async def get_draft(self, draft_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/drafts/{draft_id}")

    async def preview_draft(self, draft_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/drafts/{draft_id}/preview")

    async def edit_draft(
        self,
        draft_id: int,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        note: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/drafts/{draft_id}",
            json=_compact(operations=operations, raw=raw, note=note),
        )

    async def apply_draft(
        self,
        draft_id: int,
        *,
        confirm_destructive: bool,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/drafts/{draft_id}/apply",
            json={"confirm_destructive": confirm_destructive},
        )

    async def reject_draft(self, draft_id: int, *, reason: str | None) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/drafts/{draft_id}/reject",
            json=_compact(reason=reason),
        )

    async def generate_schema(
        self,
        prompt: str,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/schema/generate",
            json=_compact(prompt=prompt, idempotency_key=idempotency_key),
        )

    async def create_record(
        self,
        slug: str,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/records",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_record(
        self,
        slug: str,
        record_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/collections/{slug}/records/{record_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_record(self, slug: str, record_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/collections/{slug}/records/{record_id}")
        return {"deleted": True, "slug": slug, "record_id": record_id}

    async def bulk_create_records(
        self,
        slug: str,
        records: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/records/bulk-create",
            json={"records": records, "mode": mode},
            headers=_idempotency(idempotency_key),
        )

    async def bulk_update_records(
        self,
        slug: str,
        items: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/records/bulk-update",
            json={"items": items, "mode": mode},
            headers=_idempotency(idempotency_key),
        )

    async def bulk_delete_records(
        self,
        slug: str,
        record_ids: list[int],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "DELETE",
            f"/api/collections/{slug}/records/bulk-delete",
            json={"record_ids": record_ids, "mode": mode},
            headers=_idempotency(idempotency_key),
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
        params: list[tuple[str, Any]] = []
        if trash:
            params.append(("trash", "true"))
        params.extend(("filter", item) for item in filters or [])
        if q:
            params.append(("q", q))
        if sort:
            params.append(("sort", sort))
        if cursor:
            params.append(("cursor", cursor))
        params.extend(("expand", item) for item in expand or [])
        params.extend([("limit", clamp_limit(limit)), ("offset", 0)])
        payload = await self._client.request(
            "GET",
            f"/api/collections/{slug}/records",
            params=params,
        )
        payload.pop("offset", None)
        return payload

    async def get_record(
        self,
        slug: str,
        record_id: int,
        *,
        expand: list[str] | None,
    ) -> dict[str, Any]:
        params = [("expand", item) for item in expand or []]
        return await self._client.request(
            "GET",
            f"/api/collections/{slug}/records/{record_id}",
            params=params,
        )

    async def restore_record(self, slug: str, record_id: int) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/records/{record_id}/restore",
        )

    async def purge_record(
        self,
        slug: str,
        record_id: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]:
        await self._client.request(
            "DELETE",
            f"/api/collections/{slug}/records/{record_id}/purge",
            params={"confirm": "true" if confirm else "false"},
        )
        return {"purged": True, "slug": slug, "record_id": record_id}

    async def record_versions(
        self,
        slug: str,
        record_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        payload = await self._client.request(
            "GET",
            f"/api/collections/{slug}/records/{record_id}/versions",
        )
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {
            "record_id": payload.get("record_id"),
            "collection": payload.get("collection"),
            "items": page,
            "total": total,
            "limit": bounded,
            "current_version": payload.get("current_version"),
            "next_cursor": upcoming,
        }

    async def rollback_record_version(
        self,
        slug: str,
        record_id: int,
        version: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/collections/{slug}/records/{record_id}/versions/{version}/rollback",
            params={"confirm": "true" if confirm else "false"},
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
        params: list[tuple[str, Any]] = [("metric", item) for item in metrics or []]
        if group_by:
            params.append(("group_by", group_by))
        if bucket:
            params.append(("bucket", bucket))
        params.extend(("filter", item) for item in filters or [])
        if q:
            params.append(("q", q))
        return await self._client.request(
            "GET",
            f"/api/collections/{slug}/aggregate",
            params=params,
        )

    async def search_records(
        self,
        query: str,
        *,
        collections: list[str] | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params: list[tuple[str, Any]] = [("q", query)]
        params.extend(("collections", slug) for slug in collections or [])
        if cursor:
            params.append(("cursor", cursor))
        params.append(("limit", clamp_limit(limit)))
        return await self._client.request("GET", "/api/search", params=params)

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
        params = _compact(status=status, collection=collection)
        params.update({"limit": bounded, "offset": offset})
        payload = await self._client.request("GET", "/api/migrations", params=params)
        items = list(payload.get("items", []))
        total = int(payload.get("total", len(items)))
        upcoming = next_cursor(offset, len(items), total) if items else None
        return {"items": items, "total": total, "limit": bounded, "next_cursor": upcoming}

    async def list_modules(self) -> dict[str, Any]:
        return await self._client.request("GET", "/api/modules")

    async def rescan_modules(self, *, confirm: bool) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/modules/rescan",
            params={"confirm": "true" if confirm else "false"},
        )

    async def register_module(self, name: str, *, confirm: bool) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/modules/{name}/register",
            params={"confirm": "true" if confirm else "false"},
        )

    async def trust_module(self, name: str, *, confirm: bool) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/modules/{name}/trust",
            params={"confirm": "true" if confirm else "false"},
        )

    async def list_users(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        payload = await self._client.request("GET", "/api/users")
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {"items": page, "total": total, "limit": bounded, "next_cursor": upcoming}

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
        is_superadmin: bool,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/users",
            json={
                "email": email,
                "password": password,
                "display_name": display_name,
                "is_superadmin": is_superadmin,
            },
        )

    async def grant_access(
        self,
        *,
        collection: str,
        user_id: int,
        can_read: bool,
        can_write: bool,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PUT",
            f"/api/users/{user_id}/permissions",
            json={"collection": collection, "can_read": can_read, "can_write": can_write},
        )

    async def revoke_access(self, *, collection: str, user_id: int) -> dict[str, Any]:
        await self._client.request(
            "DELETE",
            f"/api/users/{user_id}/permissions/{collection}",
        )
        return {"revoked": True, "user_id": user_id, "collection": collection}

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
        params = _compact(
            actor_type=actor_type,
            actor_id=actor_id,
            operation=operation,
            result=result,
            target=target,
            since=since,
            until=until,
        )
        params.update({"limit": bounded, "offset": offset})
        payload = await self._client.request("GET", "/api/audit", params=params)
        items = list(payload.get("items", []))
        total = int(payload.get("total", len(items)))
        upcoming = next_cursor(offset, len(items), total) if items else None
        return {"items": items, "total": total, "limit": bounded, "next_cursor": upcoming}

    async def backup_list(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        payload = await self._client.request("GET", "/api/backups")
        page, total, bounded, upcoming, _offset = slice_local(
            list(payload.get("items", [])),
            cursor=cursor,
            limit=limit,
        )
        return {"items": page, "total": total, "limit": bounded, "next_cursor": upcoming}

    async def backup_create(self) -> dict[str, Any]:
        return await self._client.request("POST", "/api/backups")

    async def backup_verify(self, backup_id: str) -> dict[str, Any]:
        return await self._client.request("POST", f"/api/backups/{backup_id}/verify")

    async def backup_restore(self, backup_id: str, *, confirm: bool) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/backups/{backup_id}/restore",
            json={"confirm": confirm},
        )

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
        params = _compact(
            q=q,
            company_id=company_id,
            owner=owner,
            tag=tag,
            cursor=cursor,
        )
        if trash:
            params["trash"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/contacts", params=params)

    async def get_contact(self, contact_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/contacts/{contact_id}")

    async def create_contact(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/contacts",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_contact(
        self,
        contact_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/contacts/{contact_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_contact(self, contact_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/contacts/{contact_id}")
        return {"deleted": True, "id": contact_id}

    async def restore_contact(self, contact_id: int) -> dict[str, Any]:
        return await self._client.request("POST", f"/api/crm/contacts/{contact_id}/restore")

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
        params = _compact(q=q, owner=owner, tag=tag, cursor=cursor)
        if trash:
            params["trash"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/companies", params=params)

    async def get_company(self, company_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/companies/{company_id}")

    async def create_company(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/companies",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_company(
        self,
        company_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/companies/{company_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_company(self, company_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/companies/{company_id}")
        return {"deleted": True, "id": company_id}

    async def restore_company(self, company_id: int) -> dict[str, Any]:
        return await self._client.request("POST", f"/api/crm/companies/{company_id}/restore")

    async def list_pipelines(
        self,
        *,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        if trash:
            params["trash"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/pipelines", params=params)

    async def get_pipeline(self, pipeline_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/pipelines/{pipeline_id}")

    async def create_pipeline(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/pipelines",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_pipeline(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/pipelines/{pipeline_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_pipeline(self, pipeline_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/pipelines/{pipeline_id}")
        return {"deleted": True, "id": pipeline_id}

    async def create_pipeline_stage(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/pipelines/{pipeline_id}/stages",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_pipeline_stage(
        self,
        pipeline_id: int,
        stage_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/pipelines/{pipeline_id}/stages/{stage_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_pipeline_stage(self, pipeline_id: int, stage_id: int) -> dict[str, Any]:
        await self._client.request(
            "DELETE",
            f"/api/crm/pipelines/{pipeline_id}/stages/{stage_id}",
        )
        return {"deleted": True, "id": stage_id}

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
        params = _compact(
            q=q,
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            contact_id=contact_id,
            company_id=company_id,
            owner=owner,
            status=status,
            tag=tag,
            cursor=cursor,
        )
        if trash:
            params["trash"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/deals", params=params)

    async def get_deal(self, deal_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/deals/{deal_id}")

    async def create_deal(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/deals",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_deal(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/deals/{deal_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_deal(self, deal_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/deals/{deal_id}")
        return {"deleted": True, "id": deal_id}

    async def restore_deal(self, deal_id: int) -> dict[str, Any]:
        return await self._client.request("POST", f"/api/crm/deals/{deal_id}/restore")

    async def change_deal_stage(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/deals/{deal_id}/stage",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def deal_stage_history(
        self,
        deal_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request(
            "GET",
            f"/api/crm/deals/{deal_id}/stage-history",
            params=params,
        )

    async def aggregate_deals(
        self,
        *,
        pipeline_id: int | None,
        stage_id: int | None,
        owner: str | None,
        status: str | None,
    ) -> dict[str, Any]:
        params = _compact(
            pipeline_id=pipeline_id,
            stage_id=stage_id,
            owner=owner,
            status=status,
        )
        return await self._client.request("GET", "/api/crm/deals/aggregate", params=params)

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
        params = _compact(
            view=view,
            assignee=assignee,
            status=status,
            priority=priority,
            contact_id=contact_id,
            company_id=company_id,
            deal_id=deal_id,
            q=q,
            cursor=cursor,
        )
        if trash:
            params["trash"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/tasks", params=params)

    async def get_task(self, task_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/tasks/{task_id}")

    async def create_task(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/tasks",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_task(
        self,
        task_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/tasks/{task_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_task(self, task_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/tasks/{task_id}")
        return {"deleted": True, "id": task_id}

    async def restore_task(self, task_id: int) -> dict[str, Any]:
        return await self._client.request("POST", f"/api/crm/tasks/{task_id}/restore")

    async def list_reminders(
        self,
        *,
        task_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(task_id=task_id, status=status, cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/reminders", params=params)

    async def create_reminder(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/reminders",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_reminder(self, reminder_id: int) -> dict[str, Any]:
        await self._client.request("DELETE", f"/api/crm/reminders/{reminder_id}")
        return {"deleted": True, "id": reminder_id}

    async def list_timeline(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request(
            "GET",
            f"/api/crm/timeline/{entity_type}/{entity_id}",
            params=params,
        )

    async def add_activity(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/timeline/{entity_type}/{entity_id}/activities",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def list_comments(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request(
            "GET",
            f"/api/crm/timeline/{entity_type}/{entity_id}/comments",
            params=params,
        )

    async def add_comment(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/timeline/{entity_type}/{entity_id}/comments",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def list_notifications(
        self,
        *,
        recipient: str | None,
        unread: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(recipient=recipient, cursor=cursor)
        if unread:
            params["unread"] = "true"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/notifications", params=params)

    async def mark_notification_read(
        self,
        notification_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/notifications/{notification_id}/read",
            headers=_idempotency(idempotency_key),
        )

    async def list_jobs(
        self,
        *,
        status: str | None,
        kind: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(status=status, kind=kind, cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/jobs", params=params)

    async def retry_job(
        self,
        job_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/jobs/{job_id}/retry",
            headers=_idempotency(idempotency_key),
        )

    async def upload_attachment(
        self,
        *,
        entity_type: str,
        entity_id: int,
        filename: str,
        content_type: str | None,
        content_base64: str,
    ) -> dict[str, Any]:
        payload = _compact(
            entity_type=entity_type,
            entity_id=entity_id,
            filename=filename,
            content_type=content_type,
            content_base64=content_base64,
        )
        return await self._client.request("POST", "/api/crm/attachments/base64", json=payload)

    async def list_attachments(
        self,
        *,
        entity_type: str,
        entity_id: int,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        params["entity_type"] = entity_type
        params["entity_id"] = entity_id
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/attachments", params=params)

    async def delete_attachment(self, attachment_id: int) -> dict[str, Any]:
        return await self._client.request("DELETE", f"/api/crm/attachments/{attachment_id}")

    async def create_attachment_download_link(self, attachment_id: int) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/attachments/{attachment_id}/download-link",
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
        payload = _compact(
            entity_type=entity_type,
            filename=filename,
            content_base64=content_base64,
            mapping=mapping,
            mode=mode,
            upsert_key=upsert_key,
        )
        payload["dry_run"] = dry_run
        return await self._client.request("POST", "/api/crm/imports/base64", json=payload)

    async def import_status(self, import_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/imports/{import_id}")

    async def export(
        self,
        *,
        entity_type: str,
        export_format: str,
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"entity_type": entity_type, "format": export_format}
        for key, value in (filters or {}).items():
            if value is not None:
                params[key] = value
        content, headers = await self._client.request_bytes("GET", "/api/crm/export", params=params)
        content_type = headers.get("content-type", "application/octet-stream")
        filename = headers.get("content-disposition", "").partition("filename=")[2] or None
        return {
            "entity_type": entity_type,
            "format": export_format,
            "filename": filename,
            "content_type": content_type,
            "content_base64": base64.b64encode(content).decode("ascii"),
        }

    async def find_duplicates(
        self,
        *,
        entity_type: str,
        threshold: float,
    ) -> dict[str, Any]:
        return await self._client.request(
            "GET",
            "/api/crm/duplicates",
            params={"entity_type": entity_type, "threshold": threshold},
        )

    async def merge_duplicates(
        self,
        *,
        entity_type: str,
        primary_id: int,
        duplicate_id: int,
        field_rules: dict[str, Any] | None,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/duplicates/merge",
            json=_compact(
                entity_type=entity_type,
                primary_id=primary_id,
                duplicate_id=duplicate_id,
                field_rules=field_rules,
            ),
            headers=_idempotency(idempotency_key),
        )

    async def list_merges(
        self,
        *,
        entity_type: str | None,
        entity_id: int | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(entity_type=entity_type, entity_id=entity_id, cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/merges", params=params)

    async def list_webhooks(
        self,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/webhooks", params=params)

    async def get_webhook(self, webhook_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/webhooks/{webhook_id}")

    async def create_webhook(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/webhooks",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_webhook(
        self,
        webhook_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/webhooks/{webhook_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_webhook(self, webhook_id: int) -> dict[str, Any]:
        return await self._client.request("DELETE", f"/api/crm/webhooks/{webhook_id}")

    async def list_webhook_deliveries(
        self,
        *,
        subscription_id: int | None,
        event_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(
            subscription_id=subscription_id,
            event_id=event_id,
            status=status,
            cursor=cursor,
        )
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/webhook-deliveries", params=params)

    async def retry_webhook_delivery(
        self,
        delivery_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            f"/api/crm/webhook-deliveries/{delivery_id}/retry",
            headers=_idempotency(idempotency_key),
        )

    async def list_automations(
        self,
        *,
        trigger_event: str | None,
        enabled: bool | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(trigger_event=trigger_event, cursor=cursor)
        if enabled is not None:
            params["enabled"] = "true" if enabled else "false"
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/automations", params=params)

    async def get_automation(self, automation_id: int) -> dict[str, Any]:
        return await self._client.request("GET", f"/api/crm/automations/{automation_id}")

    async def create_automation(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "POST",
            "/api/crm/automations",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def update_automation(
        self,
        automation_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]:
        return await self._client.request(
            "PATCH",
            f"/api/crm/automations/{automation_id}",
            json=data,
            headers=_idempotency(idempotency_key),
        )

    async def delete_automation(self, automation_id: int) -> dict[str, Any]:
        return await self._client.request("DELETE", f"/api/crm/automations/{automation_id}")

    async def list_automation_runs(
        self,
        *,
        automation_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(automation_id=automation_id, status=status, cursor=cursor)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/automation-runs", params=params)

    async def report_funnel(
        self,
        *,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        params = _compact(pipeline_id=pipeline_id, owner=owner)
        if date_from is not None:
            params["from"] = date_from
        if date_to is not None:
            params["to"] = date_to
        return await self._client.request("GET", "/api/crm/reports/funnel", params=params)

    async def report_conversion(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        params = _compact(bucket=bucket, pipeline_id=pipeline_id, owner=owner)
        if date_from is not None:
            params["from"] = date_from
        if date_to is not None:
            params["to"] = date_to
        return await self._client.request("GET", "/api/crm/reports/conversion", params=params)

    async def report_revenue(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        params = _compact(bucket=bucket, pipeline_id=pipeline_id, owner=owner)
        if date_from is not None:
            params["from"] = date_from
        if date_to is not None:
            params["to"] = date_to
        return await self._client.request("GET", "/api/crm/reports/revenue", params=params)

    async def report_managers(
        self,
        *,
        pipeline_id: int | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        params = _compact(pipeline_id=pipeline_id)
        if date_from is not None:
            params["from"] = date_from
        if date_to is not None:
            params["to"] = date_to
        return await self._client.request("GET", "/api/crm/reports/managers", params=params)

    async def report_overdue_tasks(
        self,
        *,
        assignee: str | None,
        limit: int,
    ) -> dict[str, Any]:
        params = _compact(assignee=assignee)
        params["limit"] = clamp_limit(limit)
        return await self._client.request("GET", "/api/crm/reports/overdue-tasks", params=params)

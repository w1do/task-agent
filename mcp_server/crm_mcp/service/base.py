from __future__ import annotations

from typing import Any, Protocol

from ..core_client import CoreStatus


class CrmService(Protocol):
    @property
    def mode(self) -> str: ...

    @property
    def core_url(self) -> str: ...

    async def aclose(self) -> None: ...

    async def probe(self) -> CoreStatus: ...

    async def meta(self) -> dict[str, Any]: ...

    async def core_version(self) -> str: ...

    async def whoami(self) -> dict[str, Any]: ...

    async def get_settings(self) -> dict[str, Any]: ...

    async def set_auto_mode(self, enabled: bool) -> dict[str, Any]: ...

    async def get_navigation(self) -> dict[str, Any]: ...

    async def get_catalog(self, *, markdown: bool) -> dict[str, Any]: ...

    async def list_collections(self, *, cursor: str | None, limit: int) -> dict[str, Any]: ...

    async def get_collection_schema(self, slug: str) -> dict[str, Any]: ...

    async def list_views(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_view(self, slug: str, view_id: int) -> dict[str, Any]: ...

    async def create_view(
        self,
        slug: str,
        *,
        name: str,
        kind: str,
        config: dict[str, Any] | None,
        shared: bool,
        is_default: bool,
    ) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def delete_view(self, slug: str, view_id: int) -> dict[str, Any]: ...

    async def list_versions(
        self,
        slug: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def rollback_collection(self, slug: str, version: int) -> dict[str, Any]: ...

    async def create_draft(
        self,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        base_version: int | None,
        idempotency_key: str | None,
        note: str | None,
    ) -> dict[str, Any]: ...

    async def list_drafts(
        self,
        *,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_draft(self, draft_id: int) -> dict[str, Any]: ...

    async def preview_draft(self, draft_id: int) -> dict[str, Any]: ...

    async def edit_draft(
        self,
        draft_id: int,
        *,
        operations: list[dict[str, Any]] | None,
        raw: str | None,
        note: str | None,
    ) -> dict[str, Any]: ...

    async def apply_draft(
        self,
        draft_id: int,
        *,
        confirm_destructive: bool,
    ) -> dict[str, Any]: ...

    async def reject_draft(self, draft_id: int, *, reason: str | None) -> dict[str, Any]: ...

    async def generate_schema(
        self,
        prompt: str,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def create_record(
        self,
        slug: str,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_record(
        self,
        slug: str,
        record_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_record(self, slug: str, record_id: int) -> dict[str, Any]: ...

    async def bulk_create_records(
        self,
        slug: str,
        records: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def bulk_update_records(
        self,
        slug: str,
        items: list[dict[str, Any]],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def bulk_delete_records(
        self,
        slug: str,
        record_ids: list[int],
        *,
        mode: str,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def get_record(
        self,
        slug: str,
        record_id: int,
        *,
        expand: list[str] | None,
    ) -> dict[str, Any]: ...

    async def restore_record(self, slug: str, record_id: int) -> dict[str, Any]: ...

    async def purge_record(
        self,
        slug: str,
        record_id: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]: ...

    async def record_versions(
        self,
        slug: str,
        record_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def rollback_record_version(
        self,
        slug: str,
        record_id: int,
        version: int,
        *,
        confirm: bool,
    ) -> dict[str, Any]: ...

    async def aggregate_records(
        self,
        slug: str,
        *,
        metrics: list[str] | None,
        group_by: str | None,
        bucket: str | None,
        filters: list[str] | None,
        q: str | None,
    ) -> dict[str, Any]: ...

    async def search_records(
        self,
        query: str,
        *,
        collections: list[str] | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def list_migrations(
        self,
        *,
        status: str | None,
        collection: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def list_modules(self) -> dict[str, Any]: ...

    async def rescan_modules(self, *, confirm: bool) -> dict[str, Any]: ...

    async def register_module(self, name: str, *, confirm: bool) -> dict[str, Any]: ...

    async def trust_module(self, name: str, *, confirm: bool) -> dict[str, Any]: ...

    async def list_users(self, *, cursor: str | None, limit: int) -> dict[str, Any]: ...

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
        is_superadmin: bool,
    ) -> dict[str, Any]: ...

    async def grant_access(
        self,
        *,
        collection: str,
        user_id: int,
        can_read: bool,
        can_write: bool,
    ) -> dict[str, Any]: ...

    async def revoke_access(self, *, collection: str, user_id: int) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def backup_list(self, *, cursor: str | None, limit: int) -> dict[str, Any]: ...

    async def backup_create(self) -> dict[str, Any]: ...

    async def backup_verify(self, backup_id: str) -> dict[str, Any]: ...

    async def backup_restore(self, backup_id: str, *, confirm: bool) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def get_contact(self, contact_id: int) -> dict[str, Any]: ...

    async def create_contact(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_contact(
        self,
        contact_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_contact(self, contact_id: int) -> dict[str, Any]: ...

    async def restore_contact(self, contact_id: int) -> dict[str, Any]: ...

    async def list_companies(
        self,
        *,
        q: str | None,
        owner: str | None,
        tag: str | None,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_company(self, company_id: int) -> dict[str, Any]: ...

    async def create_company(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_company(
        self,
        company_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_company(self, company_id: int) -> dict[str, Any]: ...

    async def restore_company(self, company_id: int) -> dict[str, Any]: ...

    async def list_pipelines(
        self,
        *,
        trash: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_pipeline(self, pipeline_id: int) -> dict[str, Any]: ...

    async def create_pipeline(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_pipeline(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_pipeline(self, pipeline_id: int) -> dict[str, Any]: ...

    async def create_pipeline_stage(
        self,
        pipeline_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_pipeline_stage(
        self,
        pipeline_id: int,
        stage_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_pipeline_stage(self, pipeline_id: int, stage_id: int) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def get_deal(self, deal_id: int) -> dict[str, Any]: ...

    async def create_deal(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_deal(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_deal(self, deal_id: int) -> dict[str, Any]: ...

    async def restore_deal(self, deal_id: int) -> dict[str, Any]: ...

    async def change_deal_stage(
        self,
        deal_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def deal_stage_history(
        self,
        deal_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def aggregate_deals(
        self,
        *,
        pipeline_id: int | None,
        stage_id: int | None,
        owner: str | None,
        status: str | None,
    ) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def get_task(self, task_id: int) -> dict[str, Any]: ...

    async def create_task(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_task(
        self,
        task_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_task(self, task_id: int) -> dict[str, Any]: ...

    async def restore_task(self, task_id: int) -> dict[str, Any]: ...

    async def list_reminders(
        self,
        *,
        task_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def create_reminder(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_reminder(self, reminder_id: int) -> dict[str, Any]: ...

    async def list_timeline(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def add_activity(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def list_comments(
        self,
        entity_type: str,
        entity_id: int,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def add_comment(
        self,
        entity_type: str,
        entity_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def list_notifications(
        self,
        *,
        recipient: str | None,
        unread: bool,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def mark_notification_read(
        self,
        notification_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def list_jobs(
        self,
        *,
        status: str | None,
        kind: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def retry_job(
        self,
        job_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def upload_attachment(
        self,
        *,
        entity_type: str,
        entity_id: int,
        filename: str,
        content_type: str | None,
        content_base64: str,
    ) -> dict[str, Any]: ...

    async def list_attachments(
        self,
        *,
        entity_type: str,
        entity_id: int,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def delete_attachment(self, attachment_id: int) -> dict[str, Any]: ...

    async def create_attachment_download_link(self, attachment_id: int) -> dict[str, Any]: ...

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
    ) -> dict[str, Any]: ...

    async def import_status(self, import_id: int) -> dict[str, Any]: ...

    async def export(
        self,
        *,
        entity_type: str,
        export_format: str,
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]: ...

    async def find_duplicates(
        self,
        *,
        entity_type: str,
        threshold: float,
    ) -> dict[str, Any]: ...

    async def merge_duplicates(
        self,
        *,
        entity_type: str,
        primary_id: int,
        duplicate_id: int,
        field_rules: dict[str, Any] | None,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def list_merges(
        self,
        *,
        entity_type: str | None,
        entity_id: int | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def list_webhooks(
        self,
        *,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_webhook(self, webhook_id: int) -> dict[str, Any]: ...

    async def create_webhook(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_webhook(
        self,
        webhook_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_webhook(self, webhook_id: int) -> dict[str, Any]: ...

    async def list_webhook_deliveries(
        self,
        *,
        subscription_id: int | None,
        event_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def retry_webhook_delivery(
        self,
        delivery_id: int,
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def list_automations(
        self,
        *,
        trigger_event: str | None,
        enabled: bool | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def get_automation(self, automation_id: int) -> dict[str, Any]: ...

    async def create_automation(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def update_automation(
        self,
        automation_id: int,
        data: dict[str, Any],
        *,
        idempotency_key: str | None,
    ) -> dict[str, Any]: ...

    async def delete_automation(self, automation_id: int) -> dict[str, Any]: ...

    async def list_automation_runs(
        self,
        *,
        automation_id: int | None,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

    async def report_funnel(
        self,
        *,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]: ...

    async def report_conversion(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]: ...

    async def report_revenue(
        self,
        *,
        bucket: str,
        pipeline_id: int | None,
        owner: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]: ...

    async def report_managers(
        self,
        *,
        pipeline_id: int | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]: ...

    async def report_overdue_tasks(
        self,
        *,
        assignee: str | None,
        limit: int,
    ) -> dict[str, Any]: ...

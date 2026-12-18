from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    scope: str | None
    module: str
    errors: tuple[str, ...] = ()
    destructive: bool = False


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("capabilities", None, "capabilities", ()),
    ToolSpec("list_collections", "schema:read", "collections"),
    ToolSpec("get_collection_schema", "schema:read", "collections"),
    ToolSpec("create_collection", "schema:draft", "drafts", ("CONFIRMATION_REQUIRED",)),
    ToolSpec("update_collection", "schema:draft", "drafts", ("CONFIRMATION_REQUIRED",)),
    ToolSpec("rename_collection", "schema:draft", "drafts"),
    ToolSpec("delete_collection", "schema:draft", "drafts", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("add_field", "schema:draft", "drafts"),
    ToolSpec("update_field", "schema:draft", "drafts", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("rename_field", "schema:draft", "drafts"),
    ToolSpec("remove_field", "schema:draft", "drafts", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("create_draft", "schema:draft", "drafts"),
    ToolSpec("list_drafts", "schema:read", "drafts"),
    ToolSpec("get_draft", "schema:read", "drafts"),
    ToolSpec("preview_draft", "schema:read", "drafts"),
    ToolSpec("edit_draft", "schema:draft", "drafts"),
    ToolSpec("apply_draft", "schema:apply", "drafts", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("reject_draft", "schema:apply", "drafts"),
    ToolSpec("generate_schema_from_text", "schema:draft", "drafts"),
    ToolSpec("list_versions", "schema:read", "collections"),
    ToolSpec("rollback_collection", "schema:draft", "collections"),
    ToolSpec("set_view", "schema:draft", "navigation"),
    ToolSpec("list_views", "views:read", "views"),
    ToolSpec("get_view", "views:read", "views"),
    ToolSpec("create_view", "views:write", "views"),
    ToolSpec("update_view", "views:write", "views"),
    ToolSpec("delete_view", "views:write", "views"),
    ToolSpec("get_navigation", "schema:read", "navigation"),
    ToolSpec("upsert_menu_item", "schema:draft", "navigation"),
    ToolSpec("delete_menu_item", "schema:draft", "navigation"),
    ToolSpec("list_records", "records:read:{collection}", "records"),
    ToolSpec("get_record", "records:read:{collection}", "records"),
    ToolSpec("create_record", "records:write:{collection}", "records", ("IDEMPOTENCY_CONFLICT",)),
    ToolSpec(
        "update_record",
        "records:write:{collection}",
        "records",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_record",
        "records:delete:{collection}",
        "records",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("list_trash", "records:read:{collection}", "records"),
    ToolSpec("restore_record", "records:write:{collection}", "records"),
    ToolSpec(
        "purge_record",
        "records:delete:{collection}",
        "records",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("record_versions", "records:read:{collection}", "records"),
    ToolSpec(
        "rollback_record_version",
        "records:write:{collection}",
        "records",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("aggregate_records", "records:read:{collection}", "records"),
    ToolSpec("search_records", "records:read:{collection}", "records"),
    ToolSpec(
        "bulk_create_records",
        "records:write:{collection}",
        "records",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "bulk_update_records",
        "records:write:{collection}",
        "records",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "bulk_delete_records",
        "records:delete:{collection}",
        "records",
        ("IDEMPOTENCY_CONFLICT",),
        True,
    ),
    ToolSpec("list_contacts", "crm:contacts:read", "crm_contacts"),
    ToolSpec("get_contact", "crm:contacts:read", "crm_contacts"),
    ToolSpec(
        "create_contact",
        "crm:contacts:write",
        "crm_contacts",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_contact",
        "crm:contacts:write",
        "crm_contacts",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_contact",
        "crm:contacts:write",
        "crm_contacts",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("restore_contact", "crm:contacts:write", "crm_contacts"),
    ToolSpec("list_companies", "crm:companies:read", "crm_contacts"),
    ToolSpec("get_company", "crm:companies:read", "crm_contacts"),
    ToolSpec(
        "create_company",
        "crm:companies:write",
        "crm_contacts",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_company",
        "crm:companies:write",
        "crm_contacts",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_company",
        "crm:companies:write",
        "crm_contacts",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("restore_company", "crm:companies:write", "crm_contacts"),
    ToolSpec("list_pipelines", "crm:pipelines:read", "crm_pipelines"),
    ToolSpec("get_pipeline", "crm:pipelines:read", "crm_pipelines"),
    ToolSpec(
        "create_pipeline",
        "crm:pipelines:write",
        "crm_pipelines",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_pipeline",
        "crm:pipelines:write",
        "crm_pipelines",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_pipeline",
        "crm:pipelines:write",
        "crm_pipelines",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec(
        "create_pipeline_stage",
        "crm:pipelines:write",
        "crm_pipelines",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_pipeline_stage",
        "crm:pipelines:write",
        "crm_pipelines",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_pipeline_stage",
        "crm:pipelines:write",
        "crm_pipelines",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("list_deals", "crm:deals:read", "crm_deals"),
    ToolSpec("get_deal", "crm:deals:read", "crm_deals"),
    ToolSpec(
        "create_deal",
        "crm:deals:write",
        "crm_deals",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_deal",
        "crm:deals:write",
        "crm_deals",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_deal",
        "crm:deals:write",
        "crm_deals",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("restore_deal", "crm:deals:write", "crm_deals"),
    ToolSpec(
        "change_deal_stage",
        "crm:deals:write",
        "crm_deals",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("deal_stage_history", "crm:deals:read", "crm_deals"),
    ToolSpec("aggregate_deals", "crm:deals:read", "crm_deals"),
    ToolSpec("list_tasks", "crm:tasks:read", "crm_tasks"),
    ToolSpec("get_task", "crm:tasks:read", "crm_tasks"),
    ToolSpec(
        "create_task",
        "crm:tasks:write",
        "crm_tasks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_task",
        "crm:tasks:write",
        "crm_tasks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_task",
        "crm:tasks:write",
        "crm_tasks",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("restore_task", "crm:tasks:write", "crm_tasks"),
    ToolSpec("list_reminders", "crm:tasks:read", "crm_tasks"),
    ToolSpec(
        "create_reminder",
        "crm:tasks:write",
        "crm_tasks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_reminder",
        "crm:tasks:write",
        "crm_tasks",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec("list_timeline", "crm:timeline:read", "crm_timeline"),
    ToolSpec(
        "add_activity",
        "crm:timeline:write",
        "crm_timeline",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("list_comments", "crm:timeline:read", "crm_timeline"),
    ToolSpec(
        "add_comment",
        "crm:timeline:write",
        "crm_timeline",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("list_notifications", "crm:timeline:read", "crm_timeline"),
    ToolSpec(
        "mark_notification_read",
        "crm:timeline:write",
        "crm_timeline",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("upload_attachment", "crm:attachments:write", "crm_attachments"),
    ToolSpec("list_attachments", "crm:attachments:read", "crm_attachments"),
    ToolSpec(
        "delete_attachment",
        "crm:attachments:write",
        "crm_attachments",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec(
        "create_attachment_download_link",
        "crm:attachments:read",
        "crm_attachments",
    ),
    ToolSpec(
        "import_start",
        "crm:imports:write",
        "crm_import_export",
    ),
    ToolSpec("import_status", "crm:imports:read", "crm_import_export"),
    ToolSpec("export", "crm:imports:read", "crm_import_export"),
    ToolSpec("find_duplicates", "crm:dedup:read", "crm_dedup"),
    ToolSpec(
        "merge_duplicates",
        "crm:dedup:write",
        "crm_dedup",
        ("CONFIRMATION_REQUIRED", "IDEMPOTENCY_CONFLICT"),
        True,
    ),
    ToolSpec("list_merges", "crm:dedup:read", "crm_dedup"),
    ToolSpec("list_webhooks", "crm:webhooks:read", "crm_webhooks"),
    ToolSpec("get_webhook", "crm:webhooks:read", "crm_webhooks"),
    ToolSpec(
        "create_webhook",
        "crm:webhooks:write",
        "crm_webhooks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_webhook",
        "crm:webhooks:write",
        "crm_webhooks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_webhook",
        "crm:webhooks:write",
        "crm_webhooks",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec(
        "list_webhook_deliveries",
        "crm:webhooks:read",
        "crm_webhooks",
    ),
    ToolSpec(
        "retry_webhook_delivery",
        "crm:webhooks:write",
        "crm_webhooks",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("list_automations", "crm:automations:read", "crm_automations"),
    ToolSpec("get_automation", "crm:automations:read", "crm_automations"),
    ToolSpec(
        "create_automation",
        "crm:automations:write",
        "crm_automations",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "update_automation",
        "crm:automations:write",
        "crm_automations",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec(
        "delete_automation",
        "crm:automations:write",
        "crm_automations",
        ("CONFIRMATION_REQUIRED",),
        True,
    ),
    ToolSpec(
        "list_automation_runs",
        "crm:automations:read",
        "crm_automations",
    ),
    ToolSpec("report_funnel", "crm:reports:read", "crm_reports"),
    ToolSpec("report_conversion", "crm:reports:read", "crm_reports"),
    ToolSpec("report_revenue", "crm:reports:read", "crm_reports"),
    ToolSpec("report_managers", "crm:reports:read", "crm_reports"),
    ToolSpec("report_overdue_tasks", "crm:reports:read", "crm_reports"),
    ToolSpec("list_jobs", "crm:jobs:read", "task_queue"),
    ToolSpec(
        "retry_job",
        "crm:jobs:write",
        "task_queue",
        ("IDEMPOTENCY_CONFLICT",),
    ),
    ToolSpec("list_migrations", "admin:*", "migrations"),
    ToolSpec("list_modules", "schema:read", "modules"),
    ToolSpec("rescan_modules", "admin:*", "modules", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("register_module", "admin:*", "modules", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("trust_module", "admin:*", "modules", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("list_users", "admin:*", "users"),
    ToolSpec("create_user", "admin:*", "users"),
    ToolSpec("grant_access", "admin:*", "users"),
    ToolSpec("revoke_access", "admin:*", "users"),
    ToolSpec("get_audit_log", "audit:read", "audit"),
    ToolSpec("get_settings", None, "settings"),
    ToolSpec("set_auto_mode", "admin:*", "settings"),
    ToolSpec("backup_list", "admin:*", "backups"),
    ToolSpec("backup_create", "admin:*", "backups"),
    ToolSpec("backup_verify", "admin:*", "backups"),
    ToolSpec("backup_restore", "admin:*", "backups", ("CONFIRMATION_REQUIRED",), True),
    ToolSpec("whoami", None, "project"),
    ToolSpec("describe_project", "schema:read", "project"),
    ToolSpec("search_docs", None, "project"),
    ToolSpec("get_catalog", "schema:read", "project"),
    ToolSpec("check_skill_compatibility", None, "skill"),
)

TOOL_SPEC_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}
MODULES: tuple[str, ...] = tuple(sorted({spec.module for spec in TOOL_SPECS}))


def tool_spec(name: str) -> ToolSpec:
    spec = TOOL_SPEC_BY_NAME.get(name)
    if spec is None:
        raise KeyError(name)
    return spec


def scope_family(scope: str) -> str | None:
    if ":{collection}" in scope:
        return scope.split(":", 2)[0] + ":" + scope.split(":", 2)[1]
    return None


def scope_available(scope: str | None, scopes: frozenset[str] | None) -> bool:
    if scope is None or scopes is None:
        return True
    if scope in scopes:
        return True
    family = scope_family(scope)
    if family is None:
        return False
    prefix = family + ":"
    return any(item.startswith(prefix) for item in scopes)


def visibility_reason(
    spec: ToolSpec,
    *,
    scopes: frozenset[str] | None,
    disabled_modules: frozenset[str],
) -> tuple[str | None, str | None]:
    if spec.module in disabled_modules:
        return "module_disabled", None
    if not scope_available(spec.scope, scopes):
        return "missing_scope", spec.scope
    return None, None

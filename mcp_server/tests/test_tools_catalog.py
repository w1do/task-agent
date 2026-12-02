"""Tool, resource and prompt catalog exposed to MCP clients."""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    # collections and fields
    "list_collections",
    "get_collection_schema",
    "create_collection",
    "update_collection",
    "delete_collection",
    "add_field",
    "update_field",
    "remove_field",
    # records
    "list_records",
    "get_record",
    "create_record",
    "update_record",
    "delete_record",
    "search_records",
    # views, menu and navigation
    "set_view",
    "get_navigation",
    "upsert_menu_item",
    "delete_menu_item",
    # users and permissions
    "list_users",
    "create_user",
    "grant_access",
    "revoke_access",
    # field modules
    "list_modules",
    "rescan_modules",
    "register_module",
    # drafts
    "create_draft",
    "list_drafts",
    "get_draft",
    "preview_draft",
    "edit_draft",
    "apply_draft",
    "reject_draft",
    "generate_schema_from_text",
    # audit, settings, versions and rollback
    "get_audit_log",
    "get_settings",
    "set_auto_mode",
    "list_versions",
    "rollback_collection",
    # skill package
    "check_skill_compatibility",
    # project navigation
    "describe_project",
    "search_docs",
    "get_catalog",
}


async def test_tools_are_listed(stack):
    result = await stack.session.list_tools()
    names = {tool.name for tool in result.tools}
    assert EXPECTED_TOOLS <= names
    for tool in result.tools:
        assert tool.description, f"у {tool.name} нет описания"
        assert tool.inputSchema["type"] == "object"


async def test_resources_and_templates_are_listed(stack):
    resources = await stack.session.list_resources()
    uris = {str(item.uri) for item in resources.resources}
    assert {
        "crm://data-model",
        "crm://modules",
        "crm://safe-changes",
        "crm://catalog",
    } <= uris

    templates = await stack.session.list_resource_templates()
    assert "crm://collections/{slug}" in {item.uriTemplate for item in templates.resourceTemplates}


async def test_prompts_are_listed(stack):
    prompts = await stack.session.list_prompts()
    names = {prompt.name for prompt in prompts.prompts}
    assert {"build_crm_section", "safe_schema_change"} <= names


async def test_static_resources_are_readable(stack):
    data_model = await stack.session.read_resource("crm://data-model")
    assert "Коллекция" in data_model.contents[0].text

    safe_changes = await stack.session.read_resource("crm://safe-changes")
    text = safe_changes.contents[0].text
    assert "Деструктивные изменения" in text

    catalog = await stack.session.read_resource("crm://catalog")
    assert "Каталог" in catalog.contents[0].text


async def test_modules_resource_reads_core_registry(stack):
    resource = await stack.session.read_resource("crm://modules")
    payload = json.loads(resource.contents[0].text)
    assert "text" in payload["active"]
    assert "number" in payload["active"]


async def test_prompt_renders_workflow(stack):
    result = await stack.session.get_prompt("build_crm_section", {"goal": "раздел Сделки"})
    text = "\n".join(message.content.text for message in result.messages)
    assert "раздел Сделки" in text
    assert "preview_draft" in text
    assert "apply_draft" in text

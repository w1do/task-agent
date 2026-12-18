from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..config import Settings
from ..service.base import CrmService
from . import (
    attachments,
    audit,
    automations,
    backups,
    capabilities,
    collections,
    contacts,
    deals,
    dedup,
    drafts,
    imports,
    jobs,
    migrations,
    modules,
    navigation,
    pipelines,
    project,
    records,
    reports,
    skill,
    tasks,
    timeline,
    users,
    views,
    webhooks,
)


def register_all(mcp: FastMCP, service: CrmService, settings: Settings) -> None:
    capabilities.register(mcp, service, settings)
    collections.register(mcp, service)
    records.register(mcp, service)
    contacts.register(mcp, service)
    pipelines.register(mcp, service)
    deals.register(mcp, service)
    tasks.register(mcp, service)
    timeline.register(mcp, service)
    attachments.register(mcp, service)
    imports.register(mcp, service)
    dedup.register(mcp, service)
    webhooks.register(mcp, service)
    automations.register(mcp, service)
    reports.register(mcp, service)
    jobs.register(mcp, service)
    migrations.register(mcp, service)
    navigation.register(mcp, service)
    users.register(mcp, service)
    modules.register(mcp, service)
    drafts.register(mcp, service)
    audit.register(mcp, service)
    backups.register(mcp, service)
    project.register(mcp, service)
    views.register(mcp, service)
    skill.register(mcp, service)

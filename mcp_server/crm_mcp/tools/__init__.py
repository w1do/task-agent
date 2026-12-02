"""MCP tool registration."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..core_client import CoreClient
from . import audit, collections, drafts, modules, navigation, project, records, skill, users


def register_all(mcp: FastMCP, client: CoreClient) -> None:
    collections.register(mcp, client)
    records.register(mcp, client)
    navigation.register(mcp, client)
    users.register(mcp, client)
    modules.register(mcp, client)
    drafts.register(mcp, client)
    audit.register(mcp, client)
    project.register(mcp, client)
    skill.register(mcp, client)

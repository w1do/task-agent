"""Pytest fixtures: an in-process CRM core and an MCP client session over memory streams."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from helpers import Stack, open_stack


@pytest.fixture
def anyio_backend() -> str:
    """Run every async test on asyncio (the transport used in production)."""
    return "asyncio"


@pytest.fixture
async def stack(tmp_path: Path) -> AsyncIterator[Stack]:
    async with open_stack(tmp_path) as opened:
        yield opened


@pytest.fixture
async def auto_stack(tmp_path: Path) -> AsyncIterator[Stack]:
    async with open_stack(tmp_path, auto_mode=True) as opened:
        yield opened

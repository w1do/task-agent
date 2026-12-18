from __future__ import annotations

import asyncio
import hashlib

from fastapi.testclient import TestClient
from helpers import (
    agent_headers,
    build_app,
    copy_field_modules,
    make_collection,
    make_settings,
    write_module,
)
from sqlalchemy import select

from crm_core.cli import main as cli_main
from crm_core.config import get_settings
from crm_core.context import AppContext
from crm_core.models import ModuleTrust


def _module(client, name: str) -> dict:
    payload = client.get("/api/modules", headers=agent_headers()).json()
    return next(item for item in payload["modules"] if item["name"] == name)


def test_untrusted_and_changed_modules_require_trust(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    app = build_app(make_settings(tmp_path, modules_dir=modules, name="iso.db"))
    with TestClient(app) as client:
        write_module(
            modules,
            "explosive",
            module_source="raise RuntimeError('module must not execute before trust')\n",
        )
        write_module(
            modules,
            "rating",
            title="Оценка",
            module_source=(
                "def validate(value, config):\n"
                "    if not isinstance(value, int) or not 1 <= value <= 5:\n"
                "        raise ValueError('оценка должна быть от 1 до 5')\n"
                "    return value\n"
            ),
            manifest_extra={"value_schema": {"type": ["integer", "null"]}},
        )

        no_confirm = client.post("/api/modules/rescan", headers=agent_headers())
        assert no_confirm.status_code == 409
        assert no_confirm.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

        rescanned = client.post(
            "/api/modules/rescan?confirm=true",
            headers=agent_headers(),
        )
        assert rescanned.status_code == 200, rescanned.text
        failed = client.post("/api/modules/explosive/trust?confirm=true", headers=agent_headers())
        assert failed.status_code == 422
        assert failed.json()["error"]["code"] == "MODULE_REJECTED"

        rating = _module(client, "rating")
        assert rating["status"] == "untrusted_changed"
        assert "не доверен" in rating["error"]
        assert rating["sha256"] and len(rating["sha256"]) == 64

        no_confirm_trust = client.post("/api/modules/rating/trust", headers=agent_headers())
        assert no_confirm_trust.status_code == 409
        trusted = client.post("/api/modules/rating/trust?confirm=true", headers=agent_headers())
        assert trusted.status_code == 200, trusted.text
        assert trusted.json()["status"] == "active"

        make_collection(
            client,
            slug="reviews",
            name="Отзывы",
            fields=[{"key": "score", "label": "Оценка", "type": "rating"}],
        )
        created = client.post(
            "/api/collections/reviews/records",
            json={"score": 5},
            headers=agent_headers(),
        )
        assert created.status_code == 201, created.text
        invalid = client.post(
            "/api/collections/reviews/records",
            json={"score": 9},
            headers=agent_headers(),
        )
        assert invalid.status_code == 422

        write_module(
            modules,
            "rating",
            title="Оценка",
            version="1.0.1",
            module_source=(
                "def validate(value, config):\n"
                "    if not isinstance(value, int) or not 1 <= value <= 10:\n"
                "        raise ValueError('оценка должна быть от 1 до 10')\n"
                "    return value\n"
            ),
            manifest_extra={"value_schema": {"type": ["integer", "null"]}},
        )
        changed = client.post("/api/modules/rescan?confirm=true", headers=agent_headers())
        assert changed.status_code == 200, changed.text
        changed_module = _module(client, "rating")
        assert changed_module["status"] == "untrusted_changed"
        blocked = client.post(
            "/api/collections/reviews/records",
            json={"score": 9},
            headers=agent_headers(),
        )
        assert blocked.status_code == 422

        retrusted = client.post("/api/modules/rating/trust?confirm=true", headers=agent_headers())
        assert retrusted.status_code == 200
        accepted = client.post(
            "/api/collections/reviews/records",
            json={"score": 9},
            headers=agent_headers(),
        )
        assert accepted.status_code == 201, accepted.text

        write_module(
            modules,
            "flag",
            module_source="def validate(value, config):\n    return bool(value)\n",
            manifest_extra={"value_schema": {"type": ["boolean", "null"]}},
        )
        registered = client.post(
            "/api/modules/flag/register?confirm=true",
            headers=agent_headers(),
        )
        assert registered.status_code == 200, registered.text
        assert registered.json()["status"] == "untrusted_changed"
        assert client.post(
            "/api/modules/flag/trust?confirm=true",
            headers=agent_headers(),
        ).json()["status"] == "active"


def test_dangerous_imports_and_builtins_are_rejected(tmp_path):
    modules = copy_field_modules(tmp_path / "modules")
    app = build_app(make_settings(tmp_path, modules_dir=modules, name="evil.db"))
    with TestClient(app) as client:
        write_module(
            modules,
            "evil_import",
            module_source=(
                "import os\n"
                "def validate(value, config):\n"
                "    os.system('touch /tmp/crm-escape')\n"
                "    return value\n"
            ),
        )
        write_module(
            modules,
            "evil_open",
            module_source=(
                "def validate(value, config):\n"
                "    open('/tmp/crm-escape', 'w')\n"
                "    return value\n"
            ),
        )
        write_module(
            modules,
            "evil_dunder",
            module_source=(
                "def validate(value, config):\n"
                "    return value.__class__.__name__\n"
            ),
        )
        rescanned = client.post("/api/modules/rescan?confirm=true", headers=agent_headers())
        assert rescanned.status_code == 200
        for name in ("evil_import", "evil_open", "evil_dunder"):
            module = _module(client, name)
            assert module["status"] == "rejected"
            assert module["error"]
            trust = client.post(
                f"/api/modules/{name}/trust?confirm=true",
                headers=agent_headers(),
            )
            assert trust.status_code == 422
            assert trust.json()["error"]["code"] == "MODULE_REJECTED"
        rejected = client.get("/api/modules", headers=agent_headers()).json()["rejected"]
        assert {item["name"] for item in rejected} >= {"evil_import", "evil_open", "evil_dunder"}


def test_allowlist_blocks_paths_outside_roots(tmp_path):
    allowed = copy_field_modules(tmp_path / "allowed")
    outside = tmp_path / "outside"
    write_module(
        outside,
        "escape",
        module_source="def validate(value, config):\n    return value\n",
    )
    (allowed / "escape").symlink_to(outside / "escape", target_is_directory=True)
    app = build_app(
        make_settings(
            tmp_path,
            modules_dir=allowed,
            name="allow.db",
            field_modules_allowlist=[str(allowed)],
        ),
    )
    with TestClient(app) as client:
        payload = client.get("/api/modules", headers=agent_headers()).json()
        by_name = {item["name"]: item for item in payload["modules"]}
        assert by_name["text"]["status"] == "active"
        assert by_name["escape"]["status"] == "rejected"
        assert "allowlist" in by_name["escape"]["error"]

    outside_modules = copy_field_modules(tmp_path / "outside-modules")
    outside_app = build_app(
        make_settings(
            tmp_path,
            modules_dir=outside_modules,
            name="outside.db",
            field_modules_allowlist=[str(allowed)],
        ),
    )
    with TestClient(outside_app) as client:
        payload = client.get("/api/modules", headers=agent_headers()).json()
        assert payload["active"] == []
        assert payload["modules"]
        assert all(item["status"] == "rejected" for item in payload["modules"])
        assert all("allowlist" in item["error"] for item in payload["modules"])


def test_crm_init_trusts_builtin_modules_by_current_hash(tmp_path, monkeypatch):
    modules = copy_field_modules(tmp_path / "init-modules")
    db_path = tmp_path / "init.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("CRM_SECRET_KEY", "cli-secret-key-0123456789")
    monkeypatch.setenv("CRM_SUPERADMIN_EMAIL", "cli@example.com")
    monkeypatch.setenv("CRM_SUPERADMIN_PASSWORD", "cli-password")
    monkeypatch.setenv("CRM_MCP_API_KEY", "cli-agent-key")
    monkeypatch.setenv("CRM_FIELD_MODULES_DIR", str(modules))
    get_settings.cache_clear()
    try:
        assert cli_main(["init"]) == 0
        settings = get_settings()

        async def _load_trust() -> list[ModuleTrust]:
            ctx = AppContext.build(settings)
            try:
                async with ctx.session_factory() as session:
                    return list((await session.scalars(select(ModuleTrust))).all())
            finally:
                await ctx.engine.dispose()

        rows = asyncio.run(_load_trust())
        names = {row.name for row in rows}
        assert "text" in names and "ref" in names
        expected = hashlib.sha256((modules / "text" / "module.py").read_bytes()).hexdigest()
        row = next(item for item in rows if item.name == "text")
        assert row.sha256 == expected
        assert row.manifest_sha256 == hashlib.sha256(
            (modules / "text" / "manifest.json").read_bytes(),
        ).hexdigest()
        assert row.trusted_by == "bootstrap"

        get_settings.cache_clear()
        settings = get_settings()
        app = build_app(settings)
        with TestClient(app) as client:
            payload = client.get(
                "/api/modules",
                headers={"X-CRM-Agent-Key": "cli-agent-key"},
            ).json()
            assert "text" in payload["active"]
            assert payload["rejected"] == []
    finally:
        get_settings.cache_clear()

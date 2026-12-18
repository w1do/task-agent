from __future__ import annotations

from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

from .modules_registry import (
    McpToolSpec,
    MigrationSpec,
    ModuleRegistry,
    ModuleSpec,
)

if TYPE_CHECKING:
    from .context import AppContext


def _tool(name: str, scope: str, description: str) -> McpToolSpec:
    return McpToolSpec(name=name, scope=scope, description=description)


def _migration(revision: str) -> MigrationSpec:
    return MigrationSpec(
        path=f"backend/alembic/versions/{revision}.py",
        revisions=(revision,),
    )


def _backup_scheduler_task(ctx: AppContext) -> Coroutine[Any, Any, None] | None:
    if not ctx.settings.backup_scheduler_enabled:
        return None
    from .services import backup as backup_service

    return backup_service.run_backup_scheduler(ctx.settings)


def _migration_worker_task(ctx: AppContext) -> Coroutine[Any, Any, None] | None:
    if not ctx.settings.migration_worker_enabled:
        return None
    from .services import migrations as migrations_service

    return migrations_service.run_worker(ctx)


def _core_module() -> ModuleSpec:
    from .api import catalog as catalog_api
    from .api import health as health_api
    from .api import meta as meta_api
    from .api import navigation as navigation_api
    from .api import settings as settings_api

    return ModuleSpec(
        name="core",
        title="Ядро приложения",
        routers=(
            meta_api.router,
            health_api.router,
            settings_api.router,
            catalog_api.router,
            navigation_api.router,
        ),
        mcp_tool_specs=(
            _tool("whoami", "authenticated", "Кто выполняет запрос: тип актора, ключ и scopes"),
            _tool(
                "describe_project",
                "schema:read",
                "Версия ядра, коллекции, модули, настройки и правила изменений",
            ),
            _tool("search_docs", "authenticated", "Поиск по AGENTS.md, docs и каталогу ядра"),
            _tool("get_catalog", "schema:read", "Автокаталог коллекций, полей и модулей"),
            _tool("get_settings", "authenticated", "Настройки ядра, включая авторежим"),
            _tool("set_auto_mode", "admin:*", "Включить или выключить авторежим"),
            _tool("get_navigation", "schema:read", "Меню, разделы и хлебные крошки из метаданных"),
            _tool("set_view", "schema:draft", "Черновик замены описания представления коллекции"),
            _tool("upsert_menu_item", "schema:draft", "Черновик создания или обновления пункта меню"),
            _tool("delete_menu_item", "schema:draft", "Черновик удаления пункта меню с дочерними"),
            _tool(
                "check_skill_compatibility",
                "authenticated",
                "Проверка совместимости skill-пакета с MCP и ядром",
            ),
        ),
        migrations=(_migration("0001_core_initial"), _migration("0004_menu_integrity")),
        permissions=(
            "app.meta.read",
            "app.health.read",
            "app.settings.read",
            "app.settings.manage",
            "app.catalog.read",
            "app.navigation.read",
            "app.navigation.manage",
        ),
        scopes=("schema:read", "schema:draft", "admin:*"),
        locales=("ru",),
        dependencies=(),
    )


def _auth_module() -> ModuleSpec:
    from .api import auth as auth_api
    from .api import roles as roles_api
    from .api import users as users_api

    return ModuleSpec(
        name="auth",
        title="Аутентификация и пользователи",
        routers=(auth_api.router, users_api.router, roles_api.router),
        mcp_tool_specs=(
            _tool("list_users", "admin:*", "Пользователи и их права на разделы"),
            _tool("create_user", "admin:*", "Создать пользователя с паролем и правами"),
            _tool("grant_access", "admin:*", "Выдать доступ к разделу"),
            _tool("revoke_access", "admin:*", "Отозвать доступ к разделу"),
        ),
        migrations=(
            _migration("0008_scoped_keys_roles_fields"),
            _migration("0010_auth_lifecycle"),
            _migration("0025_user_locale"),
        ),
        permissions=("users.read", "users.create", "users.manage", "roles.manage"),
        scopes=("admin:*",),
        locales=("ru",),
        dependencies=("core",),
    )


def _keys_module() -> ModuleSpec:
    from .api import keys as keys_api

    return ModuleSpec(
        name="keys",
        title="Scoped-ключи агента",
        routers=(keys_api.router,),
        permissions=("keys.read", "keys.manage"),
        scopes=("admin:*",),
        locales=("ru",),
        dependencies=("auth",),
    )


def _tenants_module() -> ModuleSpec:
    from .api import tenants as tenants_api

    return ModuleSpec(
        name="tenants",
        title="Мультитенантность",
        routers=(tenants_api.router,),
        migrations=(_migration("0011_tenancy"),),
        permissions=("tenants.read", "tenants.manage"),
        scopes=("admin:*",),
        locales=("ru",),
        dependencies=("auth",),
    )


def _schema_module() -> ModuleSpec:
    from .api import collections as collections_api
    from .api import drafts as drafts_api
    from .api import schema as schema_api
    from .api import views as views_api

    return ModuleSpec(
        name="schema",
        title="Схема, коллекции и черновики",
        routers=(
            collections_api.router,
            drafts_api.router,
            schema_api.router,
            views_api.router,
        ),
        mcp_tool_specs=(
            _tool("list_collections", "schema:read", "Список коллекций со схемой и версией"),
            _tool("get_collection_schema", "schema:read", "Полная схема коллекции"),
            _tool("create_collection", "schema:draft", "Черновик создания коллекции с полями"),
            _tool("update_collection", "schema:draft", "Черновик изменения свойств коллекции"),
            _tool("rename_collection", "schema:draft", "Черновик переименования коллекции"),
            _tool("delete_collection", "schema:draft", "Черновик удаления коллекции"),
            _tool("add_field", "schema:draft", "Черновик добавления поля"),
            _tool("update_field", "schema:draft", "Черновик изменения поля"),
            _tool("rename_field", "schema:draft", "Черновик переименования поля"),
            _tool("remove_field", "schema:draft", "Черновик удаления поля"),
            _tool("create_draft", "schema:draft", "Создать черновик из операций или raw JSON"),
            _tool("list_drafts", "schema:read", "Список черновиков"),
            _tool("get_draft", "schema:read", "Черновик с операциями и статусом"),
            _tool("preview_draft", "schema:read", "Превью черновика с diff и предупреждениями"),
            _tool("edit_draft", "schema:draft", "Заменить операции черновика и пересчитать превью"),
            _tool("apply_draft", "schema:apply", "Применить черновик"),
            _tool("reject_draft", "schema:apply", "Отклонить черновик"),
            _tool("generate_schema_from_text", "schema:draft", "Черновик коллекции по текстовому запросу"),
            _tool("list_versions", "schema:read", "Версии схемы коллекции"),
            _tool("rollback_collection", "schema:draft", "Черновик отката коллекции к версии"),
            _tool("list_views", "views:read", "Представления коллекции: свои и общие"),
            _tool("get_view", "views:read", "Представление коллекции по идентификатору"),
            _tool("create_view", "views:write", "Создать представление коллекции"),
            _tool("update_view", "views:write", "Изменить представление коллекции"),
            _tool("delete_view", "views:write", "Удалить представление коллекции"),
        ),
        migrations=(
            _migration("0002_destructive_snapshots"),
            _migration("0003_record_schema_version"),
            _migration("0005_relations_soft_delete"),
            _migration("0026_views"),
        ),
        permissions=(
            "collections.read",
            "collections.manage",
            "drafts.manage",
            "schema.generate",
            "views.read",
            "views.write",
        ),
        scopes=("schema:read", "schema:draft", "schema:apply", "views:read", "views:write"),
        locales=("ru",),
        dependencies=("core", "auth"),
    )


def _records_module() -> ModuleSpec:
    from .api import records as records_api

    return ModuleSpec(
        name="records",
        title="Записи коллекций",
        routers=(records_api.router,),
        mcp_tool_specs=(
            _tool("list_records", "records:read:*", "Записи с фильтрами, поиском и пагинацией"),
            _tool("get_record", "records:read:*", "Одна запись, при необходимости со связями"),
            _tool("create_record", "records:write:*", "Создать запись"),
            _tool("update_record", "records:write:*", "Частично обновить запись"),
            _tool("delete_record", "records:delete:*", "Мягко удалить запись в корзину"),
            _tool("list_trash", "records:read:*", "Записи корзины с фильтрами и пагинацией"),
            _tool("restore_record", "records:write:*", "Восстановить запись из корзины"),
            _tool("purge_record", "records:delete:*", "Окончательно удалить запись из корзины"),
            _tool("record_versions", "records:read:*", "История версий записи"),
            _tool("rollback_record_version", "records:write:*", "Откатить запись к версии"),
            _tool("search_records", "records:read:*", "Поиск по одной или всем коллекциям"),
            _tool("aggregate_records", "records:read:*", "Агрегации и группировка записей"),
        ),
        migrations=(_migration("0007_search_tsv"),),
        permissions=(
            "records.read",
            "records.write",
            "records.delete",
            "records.aggregate",
        ),
        scopes=("records:read:*", "records:write:*", "records:delete:*"),
        locales=("ru",),
        dependencies=("schema",),
    )


def _modules_module() -> ModuleSpec:
    from .api import modules as modules_api

    return ModuleSpec(
        name="modules",
        title="Модули полей",
        routers=(modules_api.router,),
        mcp_tool_specs=(
            _tool("list_modules", "schema:read", "Реестр модулей полей"),
            _tool("rescan_modules", "admin:*", "Пересканировать каталог модулей полей"),
            _tool("register_module", "admin:*", "Зарегистрировать модуль поля по имени"),
            _tool("trust_module", "admin:*", "Подтвердить доверие модулю поля"),
        ),
        migrations=(_migration("0009_module_trust"),),
        permissions=("modules.read", "modules.manage", "modules.trust"),
        scopes=("schema:read", "admin:*"),
        locales=("ru",),
        dependencies=("core",),
    )


def _audit_module() -> ModuleSpec:
    from .api import audit as audit_api

    return ModuleSpec(
        name="audit",
        title="Журнал аудита",
        routers=(audit_api.router,),
        mcp_tool_specs=(
            _tool("get_audit_log", "audit:read", "Журнал аудита операций проекта"),
        ),
        migrations=(_migration("0012_audit_triggers"),),
        permissions=("audit.read",),
        scopes=("audit:read",),
        locales=("ru",),
        dependencies=("core",),
    )


def _backups_module() -> ModuleSpec:
    from .api import backups as backups_api

    return ModuleSpec(
        name="backups",
        title="Резервные копии",
        routers=(backups_api.router,),
        mcp_tool_specs=(
            _tool("backup_list", "admin:*", "Список резервных копий"),
            _tool("backup_create", "admin:*", "Создать резервную копию базы"),
            _tool("backup_verify", "admin:*", "Проверить резервную копию восстановлением"),
            _tool("backup_restore", "admin:*", "Восстановить базу из резервной копии"),
        ),
        background_tasks=(_backup_scheduler_task,),
        permissions=("backups.read", "backups.create", "backups.verify", "backups.restore"),
        scopes=("admin:*",),
        locales=("ru",),
        dependencies=("auth",),
    )


def _migrations_module() -> ModuleSpec:
    from .api import migrations as migrations_api

    return ModuleSpec(
        name="migrations",
        title="Фоновые миграции записей",
        routers=(migrations_api.router,),
        mcp_tool_specs=(
            _tool("list_migrations", "admin:*", "Задачи фоновой миграции записей"),
        ),
        migrations=(_migration("0006_background_migrations"),),
        background_tasks=(_migration_worker_task,),
        permissions=("migrations.read", "migrations.run"),
        scopes=("admin:*",),
        locales=("ru",),
        dependencies=("records",),
    )


def build_builtin_registry() -> ModuleRegistry:
    from crm_domain.domain_modules import build_domain_modules

    return ModuleRegistry(
        (
            _core_module(),
            _auth_module(),
            _keys_module(),
            _tenants_module(),
            _schema_module(),
            _records_module(),
            _modules_module(),
            _audit_module(),
            _backups_module(),
            _migrations_module(),
            *build_domain_modules(),
        ),
    )

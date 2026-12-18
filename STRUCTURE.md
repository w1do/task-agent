# Структура репозитория

Корень:

- `README.md`, `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `MCP.md` — точка входа, архитектура, структура, карта фич и сгенерированная документация MCP-инструментов.
- `AGENTS.md` — правила для агентов.
- `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example` — контейнеризация, compose для Dokploy, шаблон окружения.
- `.github/workflows/ci.yml` — CI: линтеры, тесты, сборка образов, проверка compose и документации.

Ядро — `backend/`:

- `backend/pyproject.toml`, `backend/uv.lock` — зависимости и команда `crm`.
- `backend/alembic.ini`, `backend/alembic/` — Alembic: синхронный `env.py`, миграции `0001_core_initial` … `0026_views` в `backend/alembic/versions/`.
- `backend/crm_core/main.py` — фабрика `create_app` (роутеры и фоновые задачи из `ModuleSpec` включённых модулей), middleware `request_id`/`trace_id`, CORS/rate limit/лимит тела/security-заголовки, обработчики ошибок, `lifespan` (модули полей, суперадмин, фоновые задачи модулей).
- `backend/crm_core/config.py` — `Settings` (PostgreSQL по умолчанию, пороги фоновых миграций, `CRM_SEARCH_CONFIG`, `CRM_ENABLED_MODULES`, CORS, rate limit, лимит тела, доверенные прокси), `CORE_VERSION`, `API_VERSION`, пути и нормализация `DATABASE_URL`.
- `backend/crm_core/modules_registry.py` — `ModuleSpec` (роутеры, `mcp_tool_specs`, миграции, фоновые задачи, права, scopes, локали, зависимости), `ModuleRegistry` с регистрацией, топологической проверкой и подключением зависимостей.
- `backend/crm_core/app_modules.py` — встроенные `ModuleSpec` (`core`, `auth`, `keys`, `tenants`, `schema`, `records`, `modules`, `audit`, `backups`, `migrations`) и фабрики фоновых задач.
- `backend/crm_core/cli.py` — команды `crm init`, `crm catalog`, `crm modules-app list`, `crm keys create|list|revoke`, `crm tenants create|list`, `crm records migrate [--collection slug]`, `crm migrations list|run`, `crm jobs list|run-once`, `crm backup ...`.
- `backend/crm_core/context.py` — `AppContext`: настройки, `AsyncEngine`, `async_sessionmaker`, реестр модулей, `rate_limiter`.
- `backend/crm_domain/attachments/`, `backend/crm_domain/import_export/`, `backend/crm_domain/dedup/`, `backend/crm_domain/webhooks/`, `backend/crm_domain/automations/`, `backend/crm_domain/reports/` — модели, сервисы и роутеры вложений, импорта/экспорта, дублей, вебхуков, автоматизаций и отчётов; `backend/crm_domain/events.py` — хуки, outbox-публикаторы и подписчики событий.
- `backend/crm_core/http_security.py` — `RateLimiter`/`InMemoryRateLimiter`, middleware rate limit и лимита тела, доверенные прокси и очистка заголовков.
- `backend/crm_core/tenancy.py` — `TenantScoped`, тенант сессии и фильтрация ORM-запросов/заполнение `tenant_id`.
- `backend/crm_core/db.py` — `AsyncEngine`/`AsyncSession`, нормализация sync/async URL (`asyncpg`, `aiosqlite`, `psycopg`), синхронный engine для бэкапов, запрет изменения/удаления `audit_log`.
- `backend/crm_core/models.py` — SQLAlchemy-модели метаданных (включая `View` — представления коллекций), записей, черновиков, пользователей, ролей (`Role`, `UserRole`), scoped-ключей (`ApiKey`), сессий/refresh/reset-токенов (`AuthSession`, `RefreshToken`, `PasswordResetToken`), доверия модулей (`ModuleTrust`), аудита и фоновых миграций (`MigrationJob`).
- `backend/crm_core/errors.py` — `CrmError`, коды ошибок и формат `error_body` с `trace_id`.
- `backend/crm_core/i18n/` — каталоги сообщений `ru.json` и `en.json`, выбор локали по `Accept-Language`/`User.locale`/настройке проекта (`__init__.py`).
- `backend/crm_core/logging.py` — structlog, маскирование секретов, чтение `request_id`/`trace_id` из контекста.
- `backend/crm_core/security.py` — JWT (access с `jti`/`sid`), хеширование паролей и ключей/токенов, `Principal` со `scopes`, `tenant_id`, `key_id`, `legacy_key`, `locale`.
- `backend/crm_core/api/` — FastAPI-роутеры: `health.py`, `meta.py`, `auth.py`, `keys.py`, `users.py`, `roles.py`, `tenants.py`, `backups.py`, `collections.py`, `records.py`, `views.py`, `migrations.py`, `drafts.py`, `schema.py`, `navigation.py`, `modules.py`, `audit.py`, `settings.py`, `catalog.py`, `schemas.py`, `deps.py`, `__init__.py` (пакет; жёсткого списка роутеров нет).
- `backend/crm_core/services/` — бизнес-логика: `access.py` (роли, права на поля, row-level, scopes), `aggregations.py`, `api_keys.py`, `audit.py`, `auth.py` (refresh/сессии/пароли/блокировка), `backup.py`, `catalog.py`, `collections.py`, `drafts.py`, `idempotency.py` (ключи идемпотентности записей), `migrations.py`, `modules.py` (доверие/подтверждение), `navigation.py`, `pagination.py`, `record_indexes.py`, `record_versions.py`, `records.py`, `records_facade.py` (идемпотентные и bulk-операции записей), `relations.py`, `roles.py`, `schema_gen.py`, `schema_sim.py`, `search_facade.py` (поиск одним запросом по коллекциям), `settings.py`, `tenants.py`, `users.py`, `versions.py`, `views.py`, `board.py`.
- `backend/crm_core/fields/` — манифест, реестр модулей полей с allowlist/AST/ограниченным `__builtins__` и ограничения ядра: `manifest.py`, `registry.py`, `constraints.py`, `jsonschema.py`, `semver.py`.
- `backend/tests/` — pytest ядра (включая `test_crm_attachments.py`, `test_crm_import.py`, `test_crm_export.py`, `test_crm_dedup.py`, `test_crm_webhooks.py`, `test_crm_automations.py`, `test_crm_reports.py`, `test_i18n.py`), в том числе `test_health.py`, `test_backup.py`, `test_env_example.py`, `test_errors_format.py`, `test_module_registry.py`, `test_modules.py`, `test_module_isolation.py`, `test_scoped_keys.py`, `test_access_rules.py`, `test_auth_lifecycle.py`, `test_tenancy.py`, `test_http_security.py`, `test_audit_trigger.py`, `test_records.py`, `test_drafts_schema.py`, `test_field_constraints.py`, `test_record_schema_version.py`, `test_drafts_idempotency_race.py`, `test_menu_integrity.py`, `test_relation_fields.py`, `test_on_delete.py`, `test_relation_resolve_n_plus_one.py`, `test_ui_schema.py`, `test_views.py`, `test_board.py`, `test_soft_delete.py`, `test_record_versions.py`, `test_record_audit_diff.py`, `test_settings_database.py`, `test_indexes.py`, `test_pagination.py`, `test_aggregations.py`, `test_filters_escape.py`, `test_injections.py`, `test_background_migration.py`, `test_search_pg.py`, `test_pg_integration.py`; PostgreSQL-фикстура `pg_url` и `pg_helpers.py` — в `backend/tests/conftest.py` и `backend/tests/pg_helpers.py`.

Доменный слой CRM — `backend/crm_domain/` (пакет поверх `crm_core`):

- `backend/crm_domain/domain_modules.py` — `ModuleSpec` доменных модулей `crm_contacts`, `crm_pipelines`, `crm_deals`, `task_queue`, `crm_tasks`, `crm_timeline`, их роутеры, MCP-описания, миграции, scopes, обработчики очереди и `startup_tasks`.
- `backend/crm_domain/common.py`, `backend/crm_domain/events.py`, `backend/crm_domain/hooks.py` — курсоры, идемпотентность, события таймлайна и ограничения удаления; `backend/crm_domain/models.py` — регистрация доменных моделей.
- `backend/crm_domain/contacts/` — `models.py`, `service.py`, `api.py` контактов и компаний.
- `backend/crm_domain/pipelines/` — `models.py`, `service.py`, `api.py` воронок, стадий и стейт-машины.
- `backend/crm_domain/deals/` — `models.py`, `service.py`, `api.py` сделок, истории стадий и агрегатов.
- `backend/crm_domain/tasks/` — `models.py`, `service.py`, `api.py` задач и напоминаний, обработчик очереди.
- `backend/crm_domain/timeline/` — `models.py`, `service.py`, `api.py` активностей, комментариев, упоминаний и уведомлений.
- `backend/crm_domain/task_queue/` — `models.py`, `service.py`, `api.py` фоновой очереди, ретраев, dead-letter и мониторинга.
- Миграции домена и новых возможностей: `backend/alembic/versions/0014_crm_contacts.py`, `backend/alembic/versions/0015_crm_pipelines.py`, `backend/alembic/versions/0016_crm_deals.py`, `backend/alembic/versions/0017_crm_tasks.py`, `backend/alembic/versions/0018_crm_timeline.py`, `backend/alembic/versions/0019_task_queue.py`, `backend/alembic/versions/0020_crm_attachments.py`, `backend/alembic/versions/0021_crm_import_export.py`, `backend/alembic/versions/0022_crm_dedup.py`, `backend/alembic/versions/0023_crm_webhooks.py`, `backend/alembic/versions/0024_crm_automations.py`, `backend/alembic/versions/0025_user_locale.py`, `backend/alembic/versions/0026_views.py`.
- Тесты домена: `backend/tests/test_crm_domain_packages.py`, `backend/tests/test_crm_contacts.py`, `backend/tests/test_crm_deals.py`, `backend/tests/test_crm_pipelines.py`, `backend/tests/test_crm_tasks.py`, `backend/tests/test_crm_timeline.py`, `backend/tests/test_task_queue.py`.

Модули полей — `field_modules/`:

- `field_modules/text/`, `field_modules/number/`, `field_modules/status/`, `field_modules/phone/`, `field_modules/first_name/`, `field_modules/last_name/`, `field_modules/requisites/`, `field_modules/ref/`, `field_modules/ref_many/`, `field_modules/lookup/`, `field_modules/rollup/` — по `manifest.json` и `module.py` в каждом каталоге.

MCP-сервер — `mcp_server/`:

- `mcp_server/pyproject.toml`, `mcp_server/uv.lock` — зависимости и команда `crm-mcp`.
- `mcp_server/crm_mcp/app.py` — сборка FastMCP, `/health`, `AgentKeyMiddleware` (`protected_app`), `build_server`.
- `mcp_server/crm_mcp/cli.py` — `crm-mcp serve`, `list-tools`, `skill build|install|check`.
- `mcp_server/crm_mcp/config.py` — настройки MCP: ключ, адрес ядра, `CRM_MCP_MODE` (`http`/`embedded`), `CRM_MCP_DISABLED_MODULES`, `CRM_TENANT`, хост/порт, каталог и автосборка skill-пакета.
- `mcp_server/crm_mcp/core_client.py` — HTTP-клиент ядра, заголовок `X-CRM-Agent-Key`, `Idempotency-Key`, проверка версии (`probe`).
- `mcp_server/crm_mcp/service/` — общий сервисный интерфейс `CrmService` (`base.py`), HTTP-реализация (`http.py`), in-process реализация с сессией и `Principal` ключа (`embedded.py`), курсорная пагинация списков (`paging.py`).
- `mcp_server/crm_mcp/registry.py`, `mcp_server/crm_mcp/availability.py`, `mcp_server/crm_mcp/mcp_doc.py` — реестр инструментов со scopes и ошибками, скрытие инструментов по scope/модулям и генерация `MCP.md`.
- `mcp_server/crm_mcp/auth.py` — проверка входящего ключа агента.
- `mcp_server/crm_mcp/errors.py` — конверт ошибок инструментов и коды `CORE_UNAVAILABLE`, `CORE_ERROR`, `VERSION_MISMATCH`.
- `mcp_server/crm_mcp/resources.py`, `mcp_server/crm_mcp/prompts.py`, `mcp_server/crm_mcp/rules.py`, `mcp_server/crm_mcp/version.py` — ресурсы, промпты, правила, версия и `SUPPORTED_CORE`.
- `mcp_server/crm_mcp/tools/` — регистрация инструментов: `capabilities.py`, `project.py`, `collections.py`, `drafts.py`, `records.py`, `migrations.py`, `navigation.py`, `views.py`, `modules.py`, `users.py`, `audit.py`, `backups.py`, `skill.py`, `contacts.py`, `pipelines.py`, `deals.py`, `tasks.py`, `timeline.py`, `jobs.py`, `attachments.py`, `imports.py`, `dedup.py`, `webhooks.py`, `automations.py`, `reports.py`, `common.py`, `__init__.py`.
- `mcp_server/crm_mcp/skill/` — сборка, установка и проверка skill-пакета: `build.py`, `check.py`, `compat.py`, `environment.py`, `install.py`, `render.py`.
- `mcp_server/tests/` — pytest MCP-сервера, в том числе `test_service_layer.py`, `test_capabilities.py`, `test_scopes.py`, `test_pagination.py`, `test_records_safety.py`, `test_bulk_records.py`, `test_search.py`, `test_mcp_doc.py`, `test_all_tools.py`, `test_crm_domain_tools_modes.py`, `test_autoservice_scenario.py`, `test_backup_tools.py`, `test_record_lifecycle.py`, `test_tools_catalog.py`, `test_scoped_keys.py`, `test_auth.py`, `test_cli.py`, `test_injections.py`.

Веб-интерфейс — `frontend/`:

- `frontend/package.json`, `frontend/pnpm-lock.yaml`, `frontend/pnpm-workspace.yaml`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/tailwind.config.js`, `frontend/eslint.config.js`, `frontend/index.html`, `frontend/nginx.conf` — сборка, настройки и прокси `/api` на `api:8000`.
- `frontend/src/main.tsx`, `frontend/src/router.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css` — вход, маршруты, оболочка, стили.
- `frontend/src/theme/tokens.ts` — токены тёмной темы, `frontend/src/theme/__tests__/tokens.test.ts` — проверка токенов и отсутствия светлых фонов и вертикальных линий таблиц.
- `frontend/src/i18n/ru.ts`, `frontend/src/i18n/en.ts`, `frontend/src/i18n/index.tsx`, `frontend/src/i18n/locale.ts`, `frontend/src/i18n/format.ts` — словари `ru`/`en`, провайдер и хуки `useT`/`useI18n`, выбор и хранение локали, форматирование дат/чисел/денег; тест `frontend/src/i18n/__tests__/i18n.test.ts`.
- `frontend/src/api/` — HTTP-клиент, хуки (`useRecords`, `useInfiniteRecords`), типы (`ui_schema`, представления, `board`) и тест `frontend/src/api/__tests__/drafts.test.ts`.
- `frontend/src/auth/` — `AuthProvider.tsx`, хранение токена и текущего пользователя.
- `frontend/src/components/` — общие компоненты, включая `frontend/src/components/layout/` (тёмная оболочка с skip-link и ориентирами), `frontend/src/components/SidebarNav.tsx` (иконочный рейл и переключатель языка), `frontend/src/components/VirtualList.tsx` (виртуализация списков), `frontend/src/components/records/` (`FieldValue.tsx`, `RecordForm.tsx`, `recordPayload.ts`, тест `frontend/src/components/records/__tests__/RecordForm.test.tsx`, тест виртуализации таблицы `frontend/src/components/records/__tests__/virtual-table.test.tsx`), `frontend/src/components/ui/` и тесты в `frontend/src/components/__tests__/`.
- `frontend/src/fields/` — динамический реестр виджетов (`registry.ts`, `registerWidget`/`resolveFieldComponent`), `FieldInput.tsx`, `types.ts`, `options.ts`, `status.ts`, `money.ts`, `useRefSearch.ts`, 18 виджетов в `frontend/src/fields/components/` (включая виртуализированный список `RefInput.tsx`), тест `frontend/src/fields/__tests__/registry.test.tsx`.
- `frontend/src/lib/` — утилиты: `errors.ts`, `format.ts`, `draftStatus.ts`, `utils.ts`.
- `frontend/src/pages/` — страницы разделов и админки: `frontend/src/pages/admin/` (`CollectionsAdminPage.tsx`, `CollectionBuilderPage.tsx`, `FieldForm.tsx`, `CollectionFieldsCard.tsx`, `VersionsCard.tsx`, `fieldFormModel.ts`), `frontend/src/pages/users/`, `frontend/src/pages/audit/`, `frontend/src/pages/draft/`, `frontend/src/pages/section/` (`useSectionRecords.ts`, `useSectionMutations.ts`, `SectionHeader.tsx`, `RecordsToolbar.tsx`, `ActiveFilters.tsx`, `RecordsTable.tsx`, `RecordsPagination.tsx`, `RecordEditorDialog.tsx`, `DeleteRecordDialog.tsx`, `sectionQuery.ts`), тест `frontend/src/pages/__tests__/SectionPage.test.tsx`.
- `frontend/src/views/` — представления и редактор: `viewConfig.ts` (URL-состояние и конфигурация), `useSectionView.ts`, `ViewSwitcher.tsx`, `ViewsPanel.tsx`, `ViewRow.tsx`, `ViewEditorDialog.tsx`, `FilterBuilder.tsx`, `ColumnPicker.tsx`, `RenameViewDialog.tsx`, `KanbanView.tsx`, `KanbanColumn.tsx`, `KanbanCard.tsx`, `CalendarView.tsx`, `calendarDates.ts`, `CardsView.tsx`, `RecordCard.tsx`, `data.ts`, `hooks.ts`, тесты `frontend/src/views/__tests__/views.test.tsx` и `frontend/src/views/__tests__/view-editor.test.tsx`.
- `frontend/src/__tests__/a11y.test.tsx` — контраст токенов, axe, фокус диалогов, skip-link и ориентиры.
- `frontend/playwright.config.ts`, `frontend/e2e/` — Playwright e2e: `env.ts`, `helpers.ts`, `start-backend.sh` (временная SQLite и `crm init`), сценарии `auth.spec.ts`, `section.spec.ts`, `views.spec.ts`, `admin.spec.ts`, `theme-i18n.spec.ts`.
- `frontend/src/test/` — настройка и хелперы тестов.

Документация — `docs/`:

- `docs/README.md` — оглавление.
- `docs/architecture.md`, `docs/api.md`, `docs/collections.md`, `docs/field-modules.md`, `docs/mcp-tools.md`, `docs/skill-package.md`, `docs/deployment.md`, `docs/backup.md`, `docs/crm-domain.md`.

Служебное:

- `scripts/e2e_acceptance.py` — сквозная приёмочная проверка (флаг `--scenario all|acceptance|autoservice`, по умолчанию `all` включает сценарий автосервиса).
- `scripts/seed_autoservice_demo.py` — идемпотентное наполнение демо-CRM автосервиса через REST ядра (коллекции, представления, воронка, сделки, задачи, роли; флаг `--core-url`, пароль демо-пользователей из `CRM_DEMO_PASSWORD` или генерируется).
- `scripts/check_docs.py` — проверка документации для CI.
- `openspec/changes/` — описания изменений и спецификации OpenSpec.

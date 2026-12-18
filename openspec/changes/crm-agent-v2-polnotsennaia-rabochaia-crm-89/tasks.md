# Tasks

## 0. Гигиена и эксплуатация

- [ ] 0.1 Переименовать `README.md` в «crm-agent»: назначение, быстрый старт, команды бэкенда/MCP/фронтенда, ссылки на `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/`; тест — проверка наличия заголовка и ссылок в `scripts/check_docs.py`
- [ ] 0.2 Создать `ARCHITECTURE.md`: сервисы, потоки данных, БД, переменные окружения, деплой; тест `scripts/check_docs.py` на полноту разделов
- [ ] 0.3 Создать `STRUCTURE.md` и `MAP.md` (фича → модуль → файлы → точки входа → MCP-инструменты); тест `scripts/check_docs.py` на существование путей
- [ ] 0.4 Создать `docs/backup.md`: расписание, хранение, команды `backup_create`/`backup_restore`/`backup_list`, проверка восстановления
- [ ] 0.5 Написать multi-stage `Dockerfile` (slim, uv, lock-файл, непривилегированный пользователь) и `.dockerignore`; тест — сборка образа в CI
- [ ] 0.6 Написать `docker-compose.yml` под Dokploy: сеть `dokploy-network`, без `ports`, `expose`/Traefik, сервисы `bootstrap` и `migrate` с `depends_on: service_completed_successfully`, PostgreSQL вне стека; тест конфигурации `docker compose config`
- [ ] 0.7 Настроить CI: `ruff`, `mypy --strict`, `pytest` backend, `pytest` MCP, `vitest`, Playwright, PostgreSQL-сервис, тесты на инъекции; кэш зависимостей, проверка укладывания в 10 минут
- [ ] 0.8 Добавить `/health` и `/ready` в `backend/crm_core/api/meta.py` (`/ready` проверяет БД и миграции); тесты `backend/tests/test_health.py`
- [ ] 0.9 Внедрить structlog и middleware `request_id`/`trace_id` в `backend/crm_core/main.py`; расширить формат ошибок до `{error: {code, message, details, trace_id}}`; тесты `backend/tests/test_errors_format.py`
- [ ] 0.10 Реализовать бэкапы: `backup_create`, `backup_restore`, `backup_list` в сервисе, CLI и MCP-инструментах; расписание и ротация; тест восстановления в CI (`backend/tests/test_backup.py`)
- [ ] 0.11 Удалить комментарии и docstring-шапки в `backend/crm_core`, переименовать размытые идентификаторы в предметные; тест `backend/tests/test_code_style.py` на отсутствие комментариев в `backend/crm_core`

## 1. Целостность данных и эволюция схемы

- [ ] 1.1 Добавить таблицу снапшотов данных черновика и снятие снапшота перед применением деструктивных операций в `services/drafts.py`; тест `backend/tests/test_destructive_snapshots.py`
- [ ] 1.2 Исправить `field.remove`: удаление ключа из JSON записей при применении, корректное предупреждение, аудит; тест `backend/tests/test_drafts_schema.py`
- [ ] 1.3 Исправить `field.type_change`: обработчик миграции модуля, отказ или подтверждение при ошибке/отсутствии обработчика, обновление `updated_at` и аудит; тест `backend/tests/test_type_change.py`
- [ ] 1.4 Исправить `PATCH` записи: несовпавшие значения не стираются молча; тест `backend/tests/test_records.py`
- [ ] 1.5 Ввести `field.rename` и `collection.rename` отдельными операциями, сохраняющими ключ/слаг при откате; тест `backend/tests/test_versions_rollback.py`
- [ ] 1.6 Откат с данными: `POST /api/collections/{slug}/rollback` восстанавливает схему и значения из снапшота; тест `backend/tests/test_versions_rollback.py`
- [ ] 1.7 Добавить `schema_version` в модель `Record`, миграцию Alembic, заполнение и фоновую миграцию записей; тест `backend/tests/test_record_schema_version.py`
- [ ] 1.8 Проверять `base_version` по всем целевым коллекциям черновика, устранить ложные конфликты; тест `backend/tests/test_drafts_conflicts.py`
- [ ] 1.9 Принимать `auto` в `DraftPayload` (`backend/crm_core/api/schemas.py`) и учитывать `description=None`; тест `backend/tests/test_drafts_schema.py`
- [ ] 1.10 Ввести ограничения полей `unique`, `default`, `computed`, строгий `required` (пробельные строки, пустые `list`/`dict`), `max_length` в ядре; тесты `backend/tests/test_field_constraints.py`
- [ ] 1.11 Перехватить `IntegrityError` по `idempotency_key` при гонке в `services/drafts.py`; тест `backend/tests/test_drafts_idempotency_race.py`
- [ ] 1.12 Сделать `MenuItem.label` уникальным и запретить циклы `parent`; тест `backend/tests/test_menu_integrity.py`

## 2. Связи и мягкое удаление

- [ ] 2.1 Реализовать модули полей `ref`, `ref_many`, `lookup`, `rollup` в `field_modules/` с манифестами и `module.py`; тесты `backend/tests/test_relation_fields.py`
- [ ] 2.2 Реализовать `on_delete` (`restrict`, `set_null`, `cascade`) в сервисе записей в одной транзакции; тесты `backend/tests/test_on_delete.py`
- [ ] 2.3 Реализовать резолв связей без N+1 через `include`/`expand` в списках и `get_record`; тест с подсчётом запросов `backend/tests/test_relation_resolve_n_plus_one.py`
- [ ] 2.4 Ввести `deleted_at`, мягкое удаление, фильтрацию удалённых, корзину и восстановление `POST /api/collections/{slug}/records/{id}/restore`; тест `backend/tests/test_soft_delete.py`
- [ ] 2.5 Реализовать окончательное удаление `purge` с `confirm: true` и правом; тест `backend/tests/test_soft_delete.py`
- [ ] 2.6 Реализовать историю версий записи (до/после) и откат к версии с подтверждением; тест `backend/tests/test_record_versions.py`
- [ ] 2.7 Писать в `AuditLog` diff до/после для мутаций записей; тест `backend/tests/test_record_audit_diff.py`

## 3. Хранение и производительность

- [ ] 3.1 Перевести `DATABASE_URL` по умолчанию на PostgreSQL, SQLite оставить для dev и быстрых тестов; тест `backend/tests/test_settings_database.py`
- [ ] 3.2 Перевести сессии, сервисы и роутеры на async SQLAlchemy 2.0 + `asyncpg`; тесты `backend/tests/conftest.py` и прогон всего `pytest`
- [ ] 3.3 Добавить индексы по полям с флагом `indexed` (generated/expression index на PostgreSQL, обычные на SQLite); тест `backend/tests/test_indexes.py`
- [ ] 3.4 Ввести `search_tsv` generated-колонку и GIN-индекс на PostgreSQL, перевести `q` на неё; тест `backend/tests/test_search_pg.py`
- [ ] 3.5 Ввести курсорную пагинацию (`cursor`, `next_cursor`) в списках записей REST и MCP; тест `backend/tests/test_pagination.py`
- [ ] 3.6 Реализовать агрегации `count`/`sum`/`avg`/`min`/`max`/`group by` эндпоинтом `GET /api/collections/{slug}/aggregate`; тест `backend/tests/test_aggregations.py`
- [ ] 3.7 Экранировать `%`, `_`, `\` в `LIKE`/`ILIKE`, валидировать сортировку и фильтры по whitelist; тесты `backend/tests/test_filters_escape.py` и `backend/tests/test_injections.py`
- [ ] 3.8 Реализовать фоновую миграцию данных при смене схемы вместо O(N)-цикла в запросе; тест `backend/tests/test_background_migration.py`
- [ ] 3.9 Прогонять интеграционные тесты на реальном PostgreSQL в CI; тест `backend/tests/test_pg_integration.py`

## 4. Безопасность и доступ

- [ ] 4.1 Реализовать scoped-ключи агента: модель, выпуск, отзыв, проверка `scopes` (`records:read:<collection>` и др.), миграция `CRM_MCP_API_KEY`; тесты `backend/tests/test_scoped_keys.py`
- [ ] 4.2 Расширить `CollectionPermission` правами на поля и row-level правилами; роли как наборы прав; тесты `backend/tests/test_access_rules.py`
- [ ] 4.3 Ввести `tenant_id` во всех таблицах, миграция Alembic, фильтрация запросов и уникальные ключи с тенантом; тесты `backend/tests/test_tenancy.py`
- [ ] 4.4 Внедрить rate limit, CORS из `Settings` и security-заголовки в `backend/crm_core/main.py`; тесты `backend/tests/test_http_security.py`
- [ ] 4.5 Реализовать refresh/revocation/logout JWT, смену и сброс пароля; тесты `backend/tests/test_auth_lifecycle.py`
- [ ] 4.6 Изолировать `field_modules`: allowlist, подпись/хэш, подтверждение для `register_module`/`rescan`; тесты `backend/tests/test_module_isolation.py`
- [ ] 4.7 Добавить триггеры PostgreSQL против `UPDATE`/`DELETE` по `audit_log` и тесты; тест `backend/tests/test_audit_trigger.py`
- [ ] 4.8 Написать тесты на инъекции (SQL, фильтры, сортировки, поиск, MCP-параметры, черновики, подделка заголовков); тест `backend/tests/test_injections.py`

## 5. Реестр модулей и MCP

- [ ] 5.1 Реализовать реестр модулей (`ModuleSpec`: роутеры, MCP-инструменты, миграции, фоновые задачи, права, локали) и `enabled_modules`; убрать жёсткий список `ROUTERS` в `backend/crm_core/api/__init__.py`; тест `backend/tests/test_module_registry.py`
- [ ] 5.2 Вынести общий сервисный слой для REST и MCP, перевести `mcp_server/crm_mcp` на него вместо `core_client.py`; тест `mcp_server/tests/test_service_layer.py`
- [ ] 5.3 Реализовать MCP-инструмент `capabilities` со списком доступных/скрытых инструментов и причинами; тест `mcp_server/tests/test_capabilities.py`
- [ ] 5.4 Скрывать MCP-инструменты по scope и отклонять вызов вне scope; тест `mcp_server/tests/test_scopes.py`
- [ ] 5.5 Перевести списки MCP на курсорную пагинацию; тест `mcp_server/tests/test_pagination.py`
- [ ] 5.6 Добавить `confirm: true` для `delete_record` и деструктивных операций, `idempotency_key` для `create_record`/`update_record`/bulk; тесты `mcp_server/tests/test_records_safety.py`
- [ ] 5.7 Реализовать bulk-операции MCP и поиск `search_records` одним запросом без обхода коллекций по одной; тесты `mcp_server/tests/test_bulk_records.py`, `mcp_server/tests/test_search.py`
- [ ] 5.8 Написать `MCP.md` с описанием каждого инструмента, параметров и ошибок; тест `mcp_server/tests/test_mcp_doc.py` на соответствие реестра и `MCP.md`
- [ ] 5.9 Написать тест `tools/call` на каждый MCP-инструмент, включая запись в `AuditLog` у мутаций; тест `mcp_server/tests/test_all_tools.py`

## 6. Доменный слой CRM

- [ ] 6.1 Ввести пакеты `crm_domain/` поверх ядра, подключаемые через `enabled_modules`; тест `backend/tests/test_crm_domain_packages.py`
- [ ] 6.2 Реализовать контакты, компании, сделки (модели, сервисы, REST, MCP-инструменты, миграции); тесты `backend/tests/test_crm_contacts.py`, `test_crm_deals.py`
- [ ] 6.3 Реализовать воронки со стейт-машиной стадий и правилами переходов; тест `backend/tests/test_crm_pipelines.py`
- [ ] 6.4 Реализовать задачи и напоминания; тест `backend/tests/test_crm_tasks.py`
- [ ] 6.5 Реализовать таймлайн активностей и комментарии с упоминаниями; тест `backend/tests/test_crm_timeline.py`
- [ ] 6.6 Реализовать вложения: хранилище, лимиты размера и типов, права доступа, подписанные ссылки; тест `backend/tests/test_crm_attachments.py`
- [ ] 6.7 Реализовать импорт/экспорт CSV/XLSX с маппингом и отчётом ошибок; тесты `backend/tests/test_crm_import.py`, `test_crm_export.py`
- [ ] 6.8 Реализовать поиск и слияние дублей контактов/компаний с переносом связей; тест `backend/tests/test_crm_dedup.py`
- [ ] 6.9 Реализовать вебхуки и события: outbox, подпись HMAC, ретраи, журнал доставок; тест `backend/tests/test_crm_webhooks.py`
- [ ] 6.10 Реализовать автоматизации «триггер → условие → действие» и уведомления; тест `backend/tests/test_crm_automations.py`
- [ ] 6.11 Реализовать отчёты и дашборды: воронка, конверсия, выручка по периодам; тест `backend/tests/test_crm_reports.py`
- [ ] 6.12 Реализовать фоновую очередь задач с ретраями и мониторингом; тест `backend/tests/test_task_queue.py`
- [ ] 6.13 Реализовать i18n backend-сообщений и локали проекта; тест `backend/tests/test_i18n.py`

## 7. Фронтенд

- [ ] 7.1 Перевести тему на тёмную: `frontend/src/index.css` — фон `#0B0C0A`, лаймовый акцент `#B6F23A`, радиусы окна 20–24px и карточек 12px, зазор 8px, красный только для негативных дельт, без белых карточек, узкий иконочный рейл, текст ≤14px, таблицы без вертикальных линий; тест `frontend/src/theme/__tests__/tokens.test.ts`
- [ ] 7.2 Реализовать `ui_schema` в манифесте/`module.py` и динамический реестр виджетов вместо статического `fieldRegistry` на 5 компонентов; тест `frontend/src/fields/__tests__/registry.test.tsx`
- [ ] 7.3 Реализовать представления таблица/kanban/календарь/карточки с переключателем; тест `frontend/src/views/__tests__/views.test.tsx`
- [ ] 7.4 Реализовать редактор представлений и сохранённые фильтры/сортировки пользователя; тест `frontend/src/views/__tests__/view-editor.test.tsx`
- [ ] 7.5 Внедрить виртуализацию строк таблицы и списков; тест `frontend/src/components/records/__tests__/virtual-table.test.tsx`
- [ ] 7.6 Перевести форму записи на partial-PATCH: отправлять только изменённые поля, не слать пустые строки; тест `frontend/src/components/records/__tests__/RecordForm.test.tsx`
- [ ] 7.7 Внедрить i18n (`ru`/`en`) интерфейса и переключатель языка; тест `frontend/src/i18n/__tests__/i18n.test.ts`
- [ ] 7.8 Пройти a11y: семантика, подписи, фокус, контраст, клавиатурная навигация; тест `frontend/src/__tests__/a11y.test.tsx`
- [ ] 7.9 Разбить `frontend/src/pages/SectionPage.tsx` (589 строк) на компоненты и хуки; тест `frontend/src/pages/__tests__/SectionPage.test.tsx`
- [ ] 7.10 Настроить Playwright e2e: вход, раздел, создание/правка записи, представления, админка, тёмная тема; тесты `frontend/e2e/*.spec.ts`
- [ ] 7.11 Актуализировать React/Vite и зависимости фронтенда; проверка `pnpm typecheck`, `pnpm lint`, `pnpm test --run`, `pnpm build`
- [ ] 7.12 Обновить `docs/architecture.md` и `MAP.md` по новым компонентам, представлениям и `ui_schema`; тест `scripts/check_docs.py`

## 8. Приёмка

Сквозной критерий приёмки:

- [ ] 8.1 Все фазы 0–7 покрыты тестами: `pytest` backend, MCP `tools/call` на каждый инструмент, `vitest`, Playwright, тесты на реальном PostgreSQL
- [ ] 8.2 CI зелёный: `ruff`, `mypy --strict`, `pytest`, `vitest`, Playwright, тесты инъекций; сборка и тесты укладываются в 10 минут
- [ ] 8.3 Деплой на staging Dokploy проходит проверку маркерами: `bootstrap`/`migrate` завершены, `/health` и `/ready` отвечают 200, старых артефактов нет
- [ ] 8.4 Документация совпадает с кодом: `README.md`, `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/*`, `MCP.md` обновлены тем же изменением
- [ ] 8.5 Агент собирает «CRM для автосервиса» end-to-end через MCP: коллекции и поля со связями, контакты, компании, сделки, воронка, задачи, отчёт по воронке; проверены запись, правка, soft delete/restore и отчёт

# Proposal

## Why

Аудит архитектуры от 2026-12-18 показал, что репозиторий остаётся конструктором коллекций с примерным слоем MCP, а не полноценной рабочей CRM:

- **schema evolution небезопасна.** `field.remove` удаляет строку `Field`, но не чистит значения в JSON записи, а предупреждение вводит в заблуждение; `PATCH` записи при этом молча стирает несовпавшие значения; `field.type_change` без обработчика миграции или при его ошибке обнуляет значения без записи в аудит и без обновления `updated_at`; `rollback` восстанавливает только схему, а `rename` в откате превращается в `add + remove`; у `Record` нет `schema_version`; многоколлекционные черновики сверяют версии не полностью и дают ложные конфликты; `auto` не принимается `DraftPayload`; нет ограничений `unique`, `default`, `computed`; `required` пропускает строки из пробелов и пустые `list`/`dict`; `max_length` не проверяется; `IntegrityError` по `idempotency_key` при гонке не обрабатывается; `description=None` игнорируется; `MenuItem.label` не уникален и допускает циклы `parent`.
- **нет связей между коллекциями.** Записи изолированы, нет relation-полей, ссылочной целостности, каскадов, без N+1 резолва, soft delete и истории версий записи.
- **хранение и производительность слабые.** По умолчанию SQLite, GIN только на PostgreSQL, индексов по ключам JSON нет, `q` идёт через `LIKE`/`to_tsvector` без индекса, `LIKE` не экранируется, `total` считается на каждый запрос, нет курсорной пагинации и агрегаций, PG-ветки не покрыты тестами.
- **права и безопасность пробелом.** Один общий ключ агента даёт права супер-администратора; нет scoped-ключей, прав на поле и запись (row-level), `tenant_id`, rate limit, CORS из Settings, security-заголовков, refresh/revocation/logout JWT, смены и сброса пароля; `module.py` исполняется без изоляции; неизменяемость `AuditLog` держится только на уровне ORM.
- **MCP — HTTP-обёртка.** `core_client.py` ходит в REST, нет `capabilities`, нет скрытия инструментов по scope, нет курсорной пагинации, `delete_record`/`create_record`/`update_record` не используют `confirm: true` и `idempotency_key`, `search_records` обходит коллекции по одной, роутеры ядра перечислены жёстким списком `ROUTERS` в `backend/crm_core/api/__init__.py`.
- **нет доменного слоя CRM.** Контакты, компании, сделки, воронки, задачи, активности, вложения, импорт/экспорт, дубли, вебхуки, автоматизации, уведомления, отчёты и фоновые задачи отсутствуют.
- **фронтенд не отвечает продукту.** Светлая тема (`frontend/src/index.css`, `--background: 0 0% 100%`), статический `fieldRegistry` на пять компонентов, только таблица, нет kanban/календаря/сохранённых фильтров, форма шлёт пустые строки, `SectionPage.tsx` — 589 строк, нет i18n, Playwright и системных a11y-требований.
- **эксплуатация не готова.** `README.md` называется «task-agent», нет `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/backup.md`, Dockerfile multi-stage, compose под Dokploy, CI, `/health` и `/ready` ядра, structured-логов, `request_id`/`trace_id` в ошибках, бэкапов и проверки восстановления; в `backend/crm_core` есть комментарии и docstring-шапки.

## What Changes

Изменение разбито на восемь фаз; каждая фаза — отдельная capability в `specs/`.

- **Фаза 0 — гигиена и эксплуатация (`ops-and-hygiene`).** README переименован в «crm-agent»; созданы `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/backup.md`. Multi-stage `Dockerfile`, compose под Dokploy (сеть `dokploy-network`, без `ports`, через `expose`/Traefik, `bootstrap` и `migrate` отдельными сервисами с `depends_on: service_completed_successfully`, PostgreSQL вне стека приложения). CI: `ruff`, `mypy --strict`, `pytest`, `vitest`, тесты на инъекции. У ядра появляются `/health` и `/ready`, structlog и `request_id`/`trace_id` в формате ошибок `{error: {code, message, details, trace_id}}`. Бэкапы: `backup_create`/`backup_restore`, расписание, проверка восстановления. Из `backend/crm_core` удаляются комментарии и docstring-шапки.
- **Фаза 1 — целостность данных и эволюция схемы (`schema-evolution-integrity`).** Деструктивные изменения снимают снапшот данных и при применении чистят/переносят данные; `rollback` восстанавливает данные; `rename` — отдельный вид изменения; у `Record` появляется `schema_version`; многоколлекционные черновики проверяют версии всех целевых коллекций без ложных конфликтов; `auto` принимается в API черновиков; вводятся `unique`, `default`, `computed`, строгий `required` (пробельные строки и пустые коллекции), проверка `max_length`, гонка `IntegrityError` по `idempotency_key`; исправляются `description=None`, уникальность `MenuItem.label` и циклы `parent`.
- **Фаза 2 — связи и мягкое удаление (`relations-and-soft-delete`).** Relation-поля `ref`, `ref_many`, `lookup`, `rollup` с `on_delete` `restrict`/`set_null`/`cascade`, резолв без N+1 через `include`/`expand`, soft delete `deleted_at` и корзина с восстановлением, история версий записи, аудит с diff до/после.
- **Фаза 3 — хранение и производительность (`storage-and-performance`).** PostgreSQL по умолчанию (SQLite только для dev и быстрых тестов), async SQLAlchemy 2.0 + asyncpg, индексы по полям с флагом `indexed`, `search_tsv` с GIN на PostgreSQL, курсорная пагинация, агрегации `count`/`sum`/`avg`/`min`/`max`/`group by`, экранирование `LIKE`, фоновая миграция данных при смене схемы вместо O(N) в Python, тесты на реальном PostgreSQL.
- **Фаза 4 — безопасность и доступ (`security-and-access`).** Scoped-ключи агента (выпуск, отзыв, scopes вида `records:read:<collection>`), роли, права на коллекцию/поле/запись (row-level правила), `tenant_id` во всех таблицах, rate limit, CORS из `Settings`, security-заголовки, refresh/revocation/logout JWT, смена и сброс пароля, изоляция `field_modules` (allowlist и подпись, `register_module`/`rescan` по подтверждению), неизменяемый `AuditLog` на уровне БД (триггеры против `UPDATE`/`DELETE`), тесты на инъекции.
- **Фаза 5 — реестр модулей и MCP (`module-registry-and-mcp`).** Реестр модулей (роутеры, MCP-инструменты, миграции, фоновые задачи, `enabled_modules`), общий сервисный слой для REST и MCP (MCP перестаёт быть HTTP-клиентом), инструмент `capabilities`, скрытие инструментов по scope, курсорная пагинация, `confirm: true` для деструктивных вызовов, `idempotency_key` на записях, bulk-операции, поиск без обхода коллекций по одной, `MCP.md` и тест `tools/call` на каждый инструмент.
- **Фаза 6 — доменный слой CRM (`crm-domain`).** Пакеты поверх ядра, включаемые через `enabled_modules`: контакты и компании, сделки, воронки со стейт-машиной стадий, задачи и напоминания, таймлайн активностей, комментарии с упоминаниями, вложения (хранилище, лимиты, типы), импорт/экспорт CSV/XLSX с маппингом и дедупликацией, поиск и слияние дублей, вебхуки и события с ретраями и подписью, автоматизации «триггер → условие → действие», уведомления, отчёты и дашборды (воронка, конверсия, выручка по периодам), фоновая очередь, i18n.
- **Фаза 7 — тёмный кабинет (`frontend-cabinet`).** Тёмная тема по правилам: фон `#0B0C0A`, один лаймовый акцент `#B6F23A`, радиус окна ~20–24px, карточек ~12px, зазор 8px, красный только для негативных дельт, белые карточки запрещены, узкий иконочный рейл, текст ≤14px, таблицы без вертикальных линий; `ui_schema` от модуля поля вместо статического `fieldRegistry`; представления таблица/kanban/календарь/карточки с редактором и сохранёнными фильтрами; виртуализация; partial-PATCH; i18n; a11y; Playwright e2e; разбиение крупных компонентов (`SectionPage.tsx`); актуализация React/Vite.

### BREAKING

- **PostgreSQL по умолчанию.** `DATABASE_URL` по умолчанию указывает на PostgreSQL; SQLite остаётся только для dev и быстрых тестов.
- **Async-стек.** Синхронные сессии SQLAlchemy заменяются на async SQLAlchemy 2.0 + asyncpg; сервисный слой и роутеры переписываются на `async`/`await`.
- **`tenant_id`.** Появляется обязательный `tenant_id` в таблицах и данных запросов; существующие записи мигрируют в тенант по умолчанию.
- **Scoped-ключи агента.** Единый `CRM_MCP_API_KEY` с правами супер-администратора заменяется scoped-ключами с выпуском и отзывом; старый ключ мигрирует в scoped-ключ с явно выданными правами.
- **`schema_version` записи.** У `Record` появляется `schema_version`; старые записи получают версию схемы, актуальную на момент миграции, и переводятся фоновой задачей.

## Capabilities

### New Capabilities

- `ops-and-hygiene`: корневые документы, Dockerfile и compose под Dokploy, CI, `/health` и `/ready`, structlog и `trace_id`, бэкапы с проверкой восстановления, чистота кода ядра.
- `schema-evolution-integrity`: безопасные деструктивные изменения с снапшотами и восстановлением данных, `rename`, `schema_version` записи, версии многоколлекционных черновиков, ограничения полей (`unique`, `default`, `computed`, `required`, `max_length`), устойчивость к гонкам идемпотентности, уникальность меню и защита от циклов.
- `relations-and-soft-delete`: relation-поля `ref`/`ref_many`/`lookup`/`rollup`, `on_delete`, резолв без N+1, soft delete и корзина, история версий записи, аудит с diff.
- `storage-and-performance`: PostgreSQL по умолчанию, async SQLAlchemy 2.0 + asyncpg, индексы `indexed`, `search_tsv` + GIN, курсорная пагинация, агрегации, экранирование `LIKE`, фоновая миграция данных, тесты на PostgreSQL.
- `security-and-access`: scoped-ключи агента, роли и права на поле/запись, `tenant_id`, rate limit, CORS из `Settings`, security-заголовки, JWT refresh/revocation/logout, смена и сброс пароля, изоляция `field_modules`, неизменяемый на уровне БД аудит, тесты на инъекции.
- `module-registry-and-mcp`: реестр модулей с роутерами, MCP-инструментами, миграциями, задачами и `enabled_modules`, общий сервисный слой REST и MCP, `capabilities`, скрытие по scope, курсоры, `confirm`, `idempotency_key`, bulk-операции, `MCP.md`, тесты `tools/call`.
- `crm-domain`: контакты и компании, сделки, воронки, задачи и напоминания, таймлайн, комментарии, вложения, импорт/экспорт, дубли, вебхуки, автоматизации, уведомления, отчёты, фоновая очередь, i18n.
- `frontend-cabinet`: тёмный кабинет по правилам пользователя, `ui_schema`, представления и сохранённые фильтры, виртуализация, partial-PATCH, i18n, a11y, Playwright, разбиение компонентов, актуализация React/Vite.

### Modified Capabilities

- Нет — изменение добавляет новые возможности; поведение коллекций и черновиков описано в новых capability с учётом существующего `crm-collections`.

## Impact

- Backend (`backend/crm_core`): модели `Record`, `Field`, `Draft`, `CollectionPermission`, `AuditLog`, меню, пользователи; сервисы `records`, `drafts`, `schema_sim`, `modules`, `versions`, `audit`, `auth`; реестр модулей; async SQLAlchemy 2.0; миграции Alembic; новый формат ошибок с `trace_id`; фоновая очередь.
- Хранение: PostgreSQL по умолчанию, JSONB, индексы по `indexed`-полям, `search_tsv` c GIN, `tenant_id`, триггеры неизменяемости аудита, снапшоты данных для отката.
- MCP (`mcp_server/crm_mcp`): вместо HTTP-клиента `core_client.py` — общий сервисный слой; реестр инструментов из модулей; `capabilities`; скрытие по scope; курсоры; `confirm`; `idempotency_key`; bulk; изменения инструментов записей; `MCP.md`.
- Доменный слой: пакеты CRM поверх ядра, подключаемые через `enabled_modules`; фоновые задачи; хранилище вложений; вебхуки и автоматизации.
- Frontend (`frontend/`): тёмная тема, `ui_schema`, представления, сохранённые фильтры, виртуализация, partial-PATCH, i18n, a11y, Playwright, разбиение `SectionPage.tsx`, обновление React/Vite.
- Ops: `Dockerfile`, compose под Dokploy (`dokploy-network`, `expose`, `bootstrap`/`migrate`), CI (`ruff`, `mypy --strict`, `pytest`, `vitest`, Playwright, PostgreSQL-тесты, тесты инъекций), `/health`, `/ready`, бэкапы и проверка восстановления.
- Документация: `README.md`, `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/backup.md`, `docs/architecture.md`, `docs/api.md`, `docs/mcp-tools.md`, `MCP.md` — актуализируются тем же изменением, что и код.
- Безопасность: scoped-ключи вместо единого супер-ключа, изоляция `field_modules`, rate limit, CORS, security-заголовки, неизменяемый аудит на уровне БД.

## Критерии приёмки

- Все фазы 0–7 закрыты задачами `tasks.md` и покрыты тестами: backend (`pytest`), MCP (`tools/call` на каждый инструмент), `vitest`, Playwright, тесты на реальном PostgreSQL.
- CI зелёный: `ruff`, `mypy --strict`, `pytest`, `vitest`, Playwright, тесты инъекций; сборка и тесты укладываются в 10 минут.
- Деплой на staging Dokploy проходит проверку маркерами: `bootstrap`/`migrate` завершаются, `/health` и `/ready` отвечают 200, старых артефактов нет.
- Документация совпадает с кодом: `README.md`, `ARCHITECTURE.md`, `STRUCTURE.md`, `MAP.md`, `docs/*`, `MCP.md` обновлены в том же изменении.
- Агент собирает «CRM для автосервиса» end-to-end: через MCP создаёт коллекции и поля со связями, заводит контакты, компании, сделки, воронку, задачи, сделку, отчёт; проходит проверка записи, правки, soft delete/restore и отчёта по воронке.

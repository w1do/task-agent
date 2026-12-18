# Резервное копирование

Сервис — `backend/crm_core/services/backup.py`. Копии создаются для SQLite и PostgreSQL по `DATABASE_URL`, хранятся в каталоге `CRM_BACKUP_DIR`, проверяются контрольной суммой и восстанавливаются через CLI, REST или MCP.

## Что пишется в каталог

- Каждая копия — два файла: `<id>.backup` (архив) и `<id>.meta.json` (манифест). `id` — время UTC `YYYYMMDDTHHMMSSffffffZ` плюс 4 байта случайного hex.
- Каталог: `CRM_BACKUP_DIR`; по умолчанию `../backups` относительно `backend/` (`Settings.resolved_backup_dir`). Относительный путь разрешается от `backend/`, а не от текущего каталога процесса.
- Манифест: `id`, `created_at`, `size`, `sha256`, `kind` (`sqlite` или `postgresql`), `encrypted`, `alembic_version`, `table_counts` (число строк по таблицам на момент копии). Размер и `sha256` считаются по файлу архива на диске.
- `kind = sqlite`: база копируется через `sqlite3.Connection.backup` во временный файл. `alembic_version` и `table_counts` читаются из копии.
- `kind = postgresql`: архив снимается `pg_dump --format=custom --no-owner --no-privileges`; `alembic_version` и счётчики таблиц берутся запросом к текущей базе. Требуются бинарники `pg_dump`/`pg_restore` в `PATH` процесса; в образе `backend` установлен `postgresql-client` Debian 13 (trixie) — PostgreSQL 17.12, версия клиента не ниже сервера PostgreSQL 16.
- Ограничение: копии пишутся только в локальный каталог, внешняя выгрузка — задача оператора (rsync/s3 по тому).
- В compose сервис `api` получает `CRM_BACKUP_DIR=/backups`; том `crm_backups` смонтирован в `/backups` и доступен пользователю `crm` (uid 1000), каталог создаётся в образе `backend` с владельцем `crm`.

## Расписание

Фоновый планировщик запускается в `lifespan` ядра только при `CRM_BACKUP_SCHEDULER_ENABLED=true` (по умолчанию `false`). `run_backup_scheduler` просыпается раз в 30 секунд, сравнивает текущую минуту UTC с `CRM_BACKUP_SCHEDULE_CRON` и при совпадении вызывает `create_backup` от имени `system`/`scheduler`. Ошибка копии логируется событием `backup_scheduler_failed`, планировщик продолжает работу.

- Формат `CRM_BACKUP_SCHEDULE_CRON` — 5 полей: минута (0–59), час (0–23), день месяца (1–31), месяц (1–12), день недели (0–7, `7` равен `0`). Поддерживаются `*`, списки через запятую, диапазоны `a-b`, шаг `/n`. По умолчанию `0 3 * * *` — ежедневно в 03:00 UTC.
- Без планировщика копии создаются только вручную: CLI, REST или MCP.

## Хранение, ротация и шифрование

- `CRM_BACKUP_KEEP` (по умолчанию `7`, минимум `1`) — сколько последних манифестов оставить. Ротация выполняется после каждого `create_backup` и отдельно командой `crm backup prune`: лишние архивы и манифесты удаляются.
- `GET /api/backups` и `crm backup list` возвращают только записи, у которых есть и манифест, и файл архива, новые сверху (по `created_at`, затем `id`); битый манифест пропускается.
- При `verify` и `restore` сверяются размер и `sha256` архива с манифестом; расхождение — `VALIDATION_ERROR` «Резервная копия повреждена: контрольная сумма не совпадает».
- Шифрование включается `CRM_BACKUP_ENCRYPTION_KEY` (ключ Fernet). Пустое значение или отсутствие переменной — архив пишется без шифрования. При заданном ключе содержимое `pg_dump`/SQLite-дампа шифруется Fernet перед записью, в манифесте `encrypted: true`. Некорректный ключ — `VALIDATION_ERROR` с полем `CRM_BACKUP_ENCRYPTION_KEY`; для зашифрованной копии без ключа или с другим ключом `verify`/`restore` возвращают `VALIDATION_ERROR`.

Ключ можно сгенерировать так:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## CLI: `crm backup ...`

Команды определены в `backend/crm_core/cli.py` (точка входа `crm` — `backend/pyproject.toml`). Результат печатается JSON в stdout, ошибка — JSON в stderr, код возврата `1`.

```bash
cd backend
uv run crm backup create
uv run crm backup list
uv run crm backup verify <backup_id>
uv run crm backup restore <backup_id> --yes
uv run crm backup prune
```

- `create` — создать копию, вернуть `id`, `created_at`, `size`, `sha256`, `kind`.
- `list` — `{"items": [...], "total": N}`.
- `verify <id>` — проверить копию восстановлением во временную базу (см. ниже).
- `restore <id> --yes` — восстановить текущую базу; без `--yes` подтверждение `false`, сервис вернёт `CONFIRMATION_REQUIRED`.
- `prune` — удалить копии сверх `CRM_BACKUP_KEEP`, вернуть `{"removed": [...]}`.

Действия CLI пишутся в аудит с актором `system`/`cli`: `backup.create`, `backup.restore`, `backup.prune`.

## REST: `/api/backups`

Роутер — `backend/crm_core/api/backups.py`. Все эндпоинты требуют права суперадминистратора (`access.require_superadmin`); агент с ключом `CRM_MCP_API_KEY` считается суперадминистратором.

| Метод и путь | Тело | Ответ |
|---|---|---|
| `GET /api/backups` | — | `{"items": [{"id", "created_at", "size", "sha256", "kind"}], "total": N}` |
| `POST /api/backups` | — | `201`, метаданные новой копии |
| `POST /api/backups/{backup_id}/verify` | — | `{"id", "ok": true, "kind", "sha256", "table_counts", "alembic_version"}` |
| `POST /api/backups/{backup_id}/restore` | `{"confirm": true}` | метаданные восстановленной копии |

`BackupRestorePayload` (`backend/crm_core/api/schemas.py`) принимает только `confirm` (по умолчанию `false`); без `confirm: true` — `409 CONFIRMATION_REQUIRED`. Успешные `create`, `restore` и `verify` пишут в `audit_log` операции `backup.create`, `backup.restore`, `backup.verify`; ошибки `restore` и `verify` через REST дополнительно фиксируются с результатом `failure`.

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"<CRM_SUPERADMIN_PASSWORD>"}' | python -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

curl -s -X POST http://localhost:8000/api/backups -H "Authorization: Bearer $TOKEN"
curl -s http://localhost:8000/api/backups -H "Authorization: Bearer $TOKEN"
curl -s -X POST http://localhost:8000/api/backups/<backup_id>/verify -H "Authorization: Bearer $TOKEN"
curl -s -X POST http://localhost:8000/api/backups/<backup_id>/restore \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"confirm":true}'
```

Коды ошибок: `FORBIDDEN` (не суперадминистратор), `NOT_FOUND` (неизвестный `backup_id` или нет файла архива/манифеста), `CONFIRMATION_REQUIRED`, `VALIDATION_ERROR` (повреждение, расшифровка, несовпадение типа БД, счётчиков таблиц или версии миграций), `BACKUP_FAILED` (500, если `pg_dump`/`pg_restore` не запустились или завершились с ошибкой).

## MCP: `backup_*`

Инструменты — `mcp_server/crm_mcp/tools/backups.py`, вызывают REST ядра; требуют ключа агента и прав суперадминистратора ядра. Отдельного инструмента очистки нет.

| Инструмент | Параметры | Что делает |
|---|---|---|
| `backup_list` | — | `GET /api/backups` |
| `backup_create` | — | `POST /api/backups` |
| `backup_verify` | `backup_id` | `POST /api/backups/{backup_id}/verify` |
| `backup_restore` | `backup_id`, `confirm` (по умолчанию `false`) | `POST /api/backups/{backup_id}/restore`; без `confirm=true` — `CONFIRMATION_REQUIRED` |

## Проверка восстановления

`verify_backup` не трогает текущую базу:

1. Находит манифест и архив, сверяет размер и `sha256`; при шифровании расшифровывает во временный каталог внутри `CRM_BACKUP_DIR` (удаляется в `finally`).
2. SQLite: восстанавливает архив во временный файл, читает `alembic_version` и `table_counts`.
3. PostgreSQL: создаёт временную базу `crm_backup_verify_<hex>` через подключение к базе `postgres` (нужны права на `CREATE DATABASE`/`DROP DATABASE`), восстанавливает туда архив через `pg_restore`, читает счётчики и версию, затем удаляет базу `DROP DATABASE ... WITH (FORCE)`.
4. Сверяет `table_counts` и `alembic_version` с манифестом. Если версия миграций в копии задана, она также должна совпадать с текущим head Alembic; иначе — `VALIDATION_ERROR`.

Восстановление `restore_backup` после `confirm=true` и проверки контрольной суммы:

- тип копии должен совпадать с типом текущей базы (`manifest.kind` против `DATABASE_URL`), иначе `VALIDATION_ERROR`;
- SQLite: файл копии через `sqlite3.backup` переносится в текущую базу;
- PostgreSQL: `pg_restore --clean --if-exists --no-owner --no-privileges` в текущую базу;
- успешное восстановление пишется в аудит как `backup.restore`.

Тесты — `backend/tests/test_backup.py` (создание, манифест, аудит, ротация, подтверждение, восстановление, проверка, повреждённый архив, шифрование, head Alembic). PostgreSQL-сценарий `test_postgres_backup_and_verify` помечен маркером `pg` и выполняется, когда `CRM_TEST_DATABASE_URL` (или `DATABASE_URL`) указывает на PostgreSQL и в `PATH` есть `pg_dump` и `pg_restore`; фикстура `pg_url` создаёт отдельную БД на время теста. В CI джоба `backend-pg` устанавливает `postgresql-client` и запускает `uv run pytest -m pg` с `CRM_TEST_DATABASE_URL` на сервис `postgres:16-alpine` (вместе с остальными PostgreSQL-тестами).

## Ветка PostgreSQL

- `kind` определяется по `make_url(database_url).get_backend_name()`: поддерживаются только `sqlite` и `postgresql`, остальные — `VALIDATION_ERROR`.
- Драйвер для `pg_dump`/`pg_restore` и синхронных подключений состояния приводится к `postgresql+psycopg` (в том числе из `postgresql+asyncpg` и `postgresql://`); параметры `--host`, `--port`, `--username`, `--dbname` передаются аргументами, пароль — переменной `PGPASSWORD` окружения дочернего процесса.
- `create_backup` снимает custom-архив `pg_dump`, затем отдельным подключением SQLAlchemy собирает `table_counts` и `alembic_version`.
- `verify_backup` создаёт временную базу и удаляет её после проверки. `restore_backup` восстанавливает в текущую базу (не пересоздаёт её).
- Для работы ветки в образе `backend` установлен `postgresql-client` (Debian 13 trixie, PostgreSQL 17.12): `pg_dump` и `pg_restore` доступны в `PATH`.

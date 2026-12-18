# Коллекции, черновики и схема

Изменения структуры (коллекции, поля, меню, права) проходят через поток черновиков: `create → preview → apply | reject`. Реализация — `backend/crm_core/services/drafts.py`, симуляция схемы — `backend/crm_core/services/schema_sim.py`.

## Жизненный цикл черновика

1. **Создание** — `POST /api/drafts`. Операции нормализуются и валидируются. Статус `invalid`, если есть ошибки, иначе `pending`.
2. **Идемпотентность** — повтор `idempotency_key` с тем же payload (`payload_hash`) возвращает существующий черновик; с другим payload — `IDEMPOTENCY_CONFLICT`. Гонка одновременного создания перехватывается по `IntegrityError` уникального ключа: возвращается уже созданный черновик (с тем же payload) или `IDEMPOTENCY_CONFLICT`.
3. **Предпросмотр** — `GET /api/drafts/{id}/preview` строит diff и классификацию `additive` или `destructive`.
4. **Применение** — `POST /api/drafts/{id}/apply`. Деструктивный черновик без подтверждения отклоняется с `CONFIRMATION_REQUIRED` («Деструктивные изменения требуют подтверждения»). Уже применённый черновик возвращается повторно без изменений. Отклонённый черновик (`rejected`) → `DRAFT_STATE_CONFLICT`; черновик со статусом `invalid` → `VALIDATION_ERROR`. Попытки, включая отказ, пишутся в аудит.
5. **Отклонение** — `POST /api/drafts/{id}/reject`.

`base_version` вычисляется из целевой коллекции, если она одна; для многоколлекционного черновика в `base_versions` сохраняется версия каждой целевой коллекции (`_derive_base_versions`). При применении проверяются только затронутые коллекции: каждая сравнивается со своей сохранённой версией, поэтому изменение посторонней коллекции не даёт ложного конфликта. Если версия затронутой коллекции изменилась параллельно, возвращается `VERSION_CONFLICT` с `details.collection`.

## Тенанты

Коллекции, поля, записи, черновики, версии, снапшоты, меню, пользователи, роли, ключи, настройки, аудит и фоновые миграции принадлежат тенанту (`tenant_id`, миграция `0011_tenancy`). Черновики, уникальные ключи и номера версий коллекции и записей действуют в пределах одного тенанта: одинаковые slug коллекций, email пользователей, метки меню, значения `unique`-полей и `idempotency_key` допустимы в разных тенантах. Запросы сервисов фильтруются по тенанту текущего principal (`backend/crm_core/tenancy.py`), поэтому обращение к id объекта другого тенанта даёт `NOT_FOUND`. Тенант по умолчанию — `default`; платформенный суперадминистратор выбирает тенант заголовком `X-Tenant`, см. [api.md](api.md#тенанты-и-изоляция).

## Автоматический режим

Флаг `auto_mode` берётся из БД (`services/settings.py::get_auto_mode`, ключ `auto_mode`); при отсутствии записи — из ENV `CRM_AUTO_MODE`. Параметр `auto` в запросе переопределяет настройку.

Функция `_auto_apply` применяет черновик **только если** классификация `additive`, diff не пуст и ошибок предпросмотра нет. Деструктивные черновики остаются `pending` и требуют явного `apply` с подтверждением.

## Что считается деструктивным

В `schema_sim.py` помечены `destructive: True`:

- `field.remove` (операция `remove_field`) — при применении ключ удаляется из JSON всех записей коллекции, значение теряется, в аудит пишется `field.remove` с числом затронутых записей; предупреждение `FIELD_DATA_LOSS` в preview содержит `records_with_values`;
- `field.type_change` (`update_field` с новым `type`) — значения мигрирует обработчик модуля (см. [field-modules.md](field-modules.md#миграция-значений-при-смене-типа)); значения, которые не конвертируются (или обработчика нет), не обнуляются молча: без подтверждения `apply` отклоняется, при `confirm_destructive=true` они сохраняются в снапшоте, заменяются `null`, а в аудит пишется `field.type_change` с числом и id примеров; `updated_at` затронутых записей обновляется. Предупреждение `FIELD_TYPE_CHANGE` содержит `migration_available`, `records_with_values`, `non_convertible_count`, `non_convertible_ids`;
- `collection.delete` — перед удалением снимается снапшот записей коллекции.

Остальные виды — `collection.create`, `collection.update`, `collection.rename`, `menu.*`, `permission.*`, `field.add`, `field.rename`, `field.update` — `destructive: False`.

## Переименование

`rename_field` (`field.rename`) и `rename_collection` (`collection.rename`) — отдельные аддитивные операции без подтверждения. Допускаются и алиасы имён операций `field.rename` / `collection.rename`; после нормализации операции получают имена `rename_field` / `rename_collection`. `update_field` с `new_key` и `update_collection` (MCP) также порождают rename-операции.

- `rename_field` переносит ключ в JSON всех записей коллекции; значения сохраняются.
- `rename_collection` меняет slug коллекции вместе со ссылками пунктов меню и прав пользователей; записи и их значения не меняются.

Откат к версии до переименования создаёт черновик с `rename_field` / `rename_collection` (по `field_id` из снапшота версии), а не с парой `add_field + remove_field`; значения сохраняются и после применения отката.

## Операции схемы

Поддерживаемые операции — `schema_sim.py::OP_MODELS`: `create_collection`, `update_collection` (`description: null` очищает описание), `rename_collection`, `delete_collection`, `add_field`, `update_field`, `rename_field`, `remove_field`, `set_view`, `upsert_menu_item`, `delete_menu_item`, `set_permission`. Тела описаны Pydantic-моделями в `schema_sim.py`. Конфигурация поля проверяется по `config_schema` его модуля (`ctx.registry.require(field_type)`) и по ограничениям ядра (см. ниже); несоответствие отклоняется.

## Ограничения полей и версия схемы записи

Ограничения задаются в настройках поля (`config`) и проверяются ядром (`fields/constraints.py`, `services/records.py::validate_payload`), а не только модулем:

- `unique: true` — значение поля уникально в коллекции; дубликат при create/PATCH отклоняется с `VALIDATION_ERROR` (`details.fields`, `details.code = "unique_violation"`);
- `default` — подставляется при создании записи, если ключ не передан в payload; значение проверяется модулем поля;
- `computed` — выражение для вычисляемого поля (ссылки на поля `amount`, `{first}`, числа, строки, операции `+ - * /`, конкатенация `+` со строками, `&`, `..`, `||`, `~`, скобки); парсер свой, без `eval` (`parse_expression` / `evaluate_expression`), самоссылки и ссылки на неизвестные поля отклоняются;
- `required` строго: пустые и пробельные строки, `[]`, `{}`, `null` считаются пустыми и дают ошибку обязательного поля;
- `max_length` — проверяется ядром до вызова модуля поля (для строк, списков и объектов).
- `indexed: true` — по JSON-ключу поля создаётся индекс (`services/record_indexes.py`): на PostgreSQL — expression index по `(data->>'key')` с приведением к `NUMERIC` для числовых полей, на SQLite — по `json_extract(data, '$."key"')`. Индекс создаётся при apply, удаляется при снятии флага, удалении поля и удалении коллекции, пересоздаётся при переименовании поля или смене типа; preview показывает планируемые действия в поле `indexes` (`create`, `drop`, `recreate`). Фильтры и сортировка по такому полю используют то же выражение.

При добавлении `unique` или `required` к полю с существующими записями preview выдаёт предупреждение `FIELD_CONSTRAINT_VIOLATION` с `constraint` (`unique` / `required`), `records`, `record_ids` и (для `unique`) числом дублирующихся значений. Модули полей объявляют эти ключи в `config_schema`.

Каждая запись хранит `schema_version` — версию схемы коллекции на момент создания/обновления/миграции (`models.py::Record`). При применении черновика, изменившего схему коллекции, записи переводятся на новую версию. Для коллекции с числом записей больше `CRM_MIGRATION_INLINE_LIMIT` миграция значений (`field.type_change`, удаление и переименование полей) выполняется фоновой задачей `MigrationJob` пакетами по `CRM_MIGRATION_BATCH_SIZE` (`services/migrations.py`, таблица `migration_jobs`, Alembic `0006_background_migrations`): apply завершается быстро и возвращает `migrations` в результате, `schema_version` записей обновляется по мере обработки пакетов, чтение до завершения возвращает значения как есть. Статус и прогресс — `GET /api/migrations`, `crm migrations list|run` (синхронный запуск в тестах и CLI), MCP `list_migrations`; завершение и ошибка пишутся в аудит (`migration.complete`, `migration.fail`), при ошибке данные не теряются, снапшот остаётся. Маленькие коллекции мигрируют синхронно в apply. Ручная команда для всех записей — `crm records migrate [--collection slug]` (`services/records.py::migrate_records`).

## Откат

`POST /api/collections/{slug}/rollback` доступен только суперадминистратору. Он **не применяет** откат: создаётся черновик через `drafts_service.create_rollback_draft` и возвращается его предпросмотр. Применение — отдельный `POST /api/drafts/{id}/apply` с обычными правилами подтверждения для деструктивных операций схемы. Черновик отката хранит `rollback_version`; при применении схема восстанавливается из `collection_versions`, а значения полей — из снапшота данных этой версии, если он есть. Если снапшота нет, preview содержит предупреждение `ROLLBACK_DATA_MISSING`, что значения не будут восстановлены.

Снимки версий хранятся в `collection_versions` (`services/versions.py::write_version`). Список — `GET /api/collections/{slug}/versions`; версия не найдена → `NOT_FOUND`.

## Снапшоты данных

Перед применением деструктивной операции (`field.remove`, `field.type_change`, `collection.delete`) `services/drafts.py` в той же транзакции сохраняет записи затронутой коллекции в таблицу `data_snapshots` (`models.py::DataSnapshot`, ревизия Alembic `0002_destructive_snapshots`): `collection_id`, `collection_version_id`, `collection_slug`, `version` (версия до изменения), `draft_id`, `operation`, актор и `records` (id и JSON-данные записей). Снапшот снимается только после проверки подтверждения и версии. При сбое применения снапшот сохраняется отдельной записью, а причина сбоя пишется в аудит.

## Генерация из текста

`POST /api/schema/generate` (`services/schema_gen.py::generate_draft`) — детерминированная эвристика, без LLM:

- пустой `prompt` → `VALIDATION_ERROR`;
- имя раздела (`generate_operations` → `collection_name`) берётся:
  1. из фраз «коллекция / раздел / список / таблица / справочник <имя>», если они есть в запросе;
  2. иначе из заголовка до двоеточия, например `Сделки: поля ...` → «Сделки» (`_prefix_name`; заголовок не должен начинаться со служебного слова, содержать цифры, ключевые слова полей или быть длиннее 4 слов);
  3. иначе «Новая коллекция».
  Имя переводится в slug (транслитерация кириллицы), при коллизии добавляется суффикс `-2`, `-3`, …;
- статусы берутся из фразы «статус: …», по умолчанию `new`, `in_progress`, `won`, `lost`;
- поля выбираются по ключевым словам (телефон, сумма, дата, email и др.);
- результат — обычный черновик с примечанием «Сгенерировано по текстовому запросу».

## Записи и валидация

`services/records.py::validate_payload` проверяет значения по полям коллекции: неизвестные ключи дают явную ошибку «неизвестное поле», ограничения ядра применяются до модуля поля, значения нормализуются хуком модуля `registry.validate_value`. Поля `lookup` и `rollup` только для чтения: переданное значение отклоняется ошибкой `поле только для чтения`. Частичное обновление (`PATCH`) сливает данные с существующей записью; если хотя бы одно переданное значение не прошло валидацию, запись не меняется целиком (значения не стираются молча). Ошибки → `VALIDATION_ERROR` с `details.fields`. Ответ записи содержит `schema_version`, `deleted_at`, `deleted_by`, вычисленные значения `lookup`/`rollup` в `data` и (при `include`/`expand`) секцию `expanded`.

Ссылочные поля `ref` и `ref_many` проверяются при создании и обновлении: целевая коллекция задаётся `config.target`, каждая ссылка должна указывать на существующую и не удалённую запись, иначе `VALIDATION_ERROR` с `details.fields` (сообщение «запись … не найдена» или «запись … удалена»). Конфигурация fields связей описана в [field-modules.md](field-modules.md#модули-связей-ref-ref_many-lookup-rollup).

## Представления коллекций

Представления хранятся в таблице `views` (`backend/crm_core/models.py::View`, миграция `0026_views`): `collection_id`, `name`, `kind` (`table`, `kanban`, `calendar`, `cards`), `config` (JSON: `filters`, `sort`, `columns`, `group_by`, `date_field`, `card_fields`), `owner`, `shared`, `is_default`; модель tenant-aware. Владелец — `owner` (email пользователя или `agent` для ключа агента).

Права: свои представления читает и меняет любой пользователь с чтением коллекции; общие (`shared=true`) создаёт, изменяет и удаляет только суперадминистратор или ключ со scope записи схемы (`views:read`/`views:write` обязательны для маршрутов представлений). Конфигурация валидируется `services/views.py::validate_view_config` по схеме коллекции и правам на поля: поля должны существовать и быть доступны на чтение, фильтры и сортировка проходят тот же whitelist/валидацию, что список записей, `group_by` — `status`/`ref`/select-виджет (обязателен для `kanban`), `date_field` — date/datetime (обязателен для `calendar`). Аудит: `view.create`, `view.update`, `view.delete`, `view.default`.

При изменении схемы черновиком (`services/drafts.py`) представления синхронизируются: при удалении поля ссылки на него убираются из `filters`/`sort`/`columns`/`card_fields`, `group_by`/`date_field` снимаются; представление `kanban` без обязательного `group_by` или `calendar` без `date_field` удаляется; при удалении коллекции представления удаляются. Масштабная доска записей по значению поля — `GET /api/collections/{slug}/board` (см. [api.md](api.md#записи--apirecordspy)).

## Связи и удаление записей

Удаление записи (`DELETE /api/collections/{slug}/records/{id}`) мягкое: выставляются `deleted_at` и `deleted_by`, запись скрывается из обычных списков, `GET` и ссылок (`ref`/`lookup`/`rollup` игнорируют удалённые цели), уникальность также не учитывает удалённые записи. Корзина — `GET /api/collections/{slug}/records?trash=true`; восстановление — `POST /api/collections/{slug}/records/{id}/restore`, оно проверяет конфликт `unique`, существование и отсутствие удаления у ref-целей (`VALIDATION_ERROR`). Окончательное удаление — `DELETE /api/collections/{slug}/records/{id}/purge?confirm=true`: доступно только записи из корзины, требует подтверждения (`CONFIRMATION_REQUIRED`) и права управления разделом (суперадминистратор или `can_write` по коллекции — `access.require_manage`), иначе `FORBIDDEN`.

Правило `on_delete` задаётся в `config` поля `ref`/`ref_many` и выполняется при удалении целевой записи в той же транзакции: `restrict` (по умолчанию) возвращает `RECORD_IN_USE` с `details.count`, `details.record_ids` и `details.references` (коллекция, поле, число и первые id ссылающихся записей), `set_null` очищает ссылку или удаляет id из списка, `cascade` мягко удаляет связанные записи (включая цепочки) с `cascade_from` в аудите. Каждое затронутое удаление и обнуление пишется в аудит и историю версий записи. При `restrict` изменения не применяются.

## История версий записи

Каждое создание, обновление, мягкое удаление, восстановление и откат записи сохраняет версию в таблице `record_versions` (ревизия Alembic `0005_relations_soft_delete`): `version` (нумерация с 1 в пределах записи), `operation`, `before`/`after` (JSON-значения), `actor_type`, `actor_id`, `created_at`. Список — `GET /api/collections/{slug}/records/{id}/versions` (включая записи в корзине; отсутствующая запись → `NOT_FOUND`); откат — `POST /api/collections/{slug}/records/{id}/versions/{version}/rollback?confirm=true`: без `confirm=true` возвращается `CONFIRMATION_REQUIRED`, значения проверяются текущей схемой (required, неизвестные поля, `unique`, ref-цели), создаётся новая версия с операцией `rollback` и запись аудита; неизвестная версия → `NOT_FOUND`.

`AuditLog` для мутаций записей хранит `details.before` и `details.after` — только изменённые поля (для создания `before: {}`, для удаления `after: {}`); значения полей с ключами, содержащими `password`, `secret`, `token`, `api_key`, `credential`, `authorization`, `cookie`, маскируются как `***`. Журнал остаётся дописываемым.

## Меню и целостность

`MenuItem.label` уникален в пределах родителя и тенанта (уникальное ограничение и частичный уникальный индекс корневых пунктов с `tenant_id`; ревизии Alembic `0004_menu_integrity` и `0011_tenancy`). Циклы в `parent` (узел сам себе родитель или ссылка на потомка) отклоняются при проверке черновика ошибкой `INVALID_REFERENCE` с `details.code = "menu_cycle"`.

Фильтры, поиск и сортировка списка записей — в [api.md](api.md#параметры-списка-записей).

## Аудит

`AuditLog` дописываемый: `before_update` и `before_delete` ORM выбрасывают `AuditLogImmutableError` (`AUDIT_IMMUTABLE`), а на уровне БД миграция `0012_audit_triggers` создаёт триггеры против `UPDATE`/`DELETE` (и `TRUNCATE` в PostgreSQL); на SQLite используются `BEFORE UPDATE`/`DELETE` с `RAISE(ABORT)`. Чтение — `GET /api/audit` (в пределах тенанта). Мутации записей (`record.create`, `record.update`, `record.delete`, `record.restore`, `record.purge`, `record.rollback`, а также `on_delete:set_null`) пишут `details.before`/`details.after` с изменёнными полями и маскированием секретов (см. [История версий записи](#история-версий-записи)).

## Коды ошибок

Источник — `backend/crm_core/errors.py` (`CODE_STATUS`).

| Код | HTTP | Когда |
|---|---|---|
| `VALIDATION_ERROR` | 422 | неверные данные, фильтр, сортировка, пустой prompt |
| `INVALID_JSON` | 422 | тело запроса не разбирается как JSON |
| `MODULE_REJECTED` | 422 | модуль поля не прошёл проверку совместимости |
| `UNAUTHORIZED` | 401 | нет или неверный токен / ключ агента |
| `FORBIDDEN` | 403 | нет права (раздел или операция) |
| `AUDIT_IMMUTABLE` | 403 | попытка изменить или удалить запись аудита |
| `RATE_LIMITED` | 429 | превышен rate limit (заголовок `Retry-After`) |
| `PAYLOAD_TOO_LARGE` | 413 | тело запроса больше `CRM_MAX_BODY_BYTES` |
| `NOT_FOUND` | 404 | коллекция, запись, версия, пользователь не найдены |
| `METHOD_NOT_ALLOWED` | 405 | метод не поддерживается маршрутом |
| `VERSION_CONFLICT` | 409 | `base_version` устарел |
| `IDEMPOTENCY_CONFLICT` | 409 | тот же `idempotency_key` с другим payload |
| `NAME_CONFLICT` | 409 | дубликат имени (например, email пользователя) |
| `CONFIRMATION_REQUIRED` | 409 | деструктивный черновик без подтверждения |
| `INVALID_REFERENCE` | 409 | ссылка на несуществующую коллекцию или цикл в меню (`details.code = menu_cycle`) |
| `RECORD_IN_USE` | 409 | удаление записи запрещено правилом `on_delete: restrict`; в `details` перечень ссылающихся записей |
| `DRAFT_STATE_CONFLICT` | 409 | недопустимый переход состояния черновика |
| `INTERNAL_ERROR` | 500 | прочие ошибки, без деталей в ответе |
| `INVALID_STAGE_TRANSITION` | 409 | запрещённый правилами переход сделки по стадиям |
| `STAGE_REQUIRED_FIELDS` | 422 | не заполнены обязательные поля целевой стадии |
| `LOST_REASON_REQUIRED` | 422 | переход в lost-стадию без причины проигрыша |
| `FORBIDDEN_SCOPE` | 403 | ключу агента не хватает scope (`details.required_scope`) |
| `TOO_MANY_ATTEMPTS` | 429 | блокировка входа после неудачных попыток |
| `ATTACHMENT_TYPE_NOT_ALLOWED` | 422 | тип или расширение вложения не из белого списка |
| `ATTACHMENT_CONTENT_MISMATCH` | 422 | сигнатура содержимого не соответствует заявленному типу |
| `INVALID_ATTACHMENT_LINK` | 403 | подписанная ссылка на вложение неверна или истекла |
| `IMPORT_FAILED` | 422 | импорт не выполнен |
| `WEBHOOK_URL_BLOCKED` | 422 | адрес вебхука запрещён (схема, приватный диапазон, DNS) |
| `MERGE_CONFLICT` | 409 | записи нельзя объединить (тот же id, уже слита/удалена, чужой тенант) |

Сообщения локализуются по `Accept-Language`, локали пользователя и настройке проекта `locale` с fallback на язык `CRM_DEFAULT_LOCALE`; коды стабильны (см. [crm-domain.md](crm-domain.md#i18n-backend-сообщений)).

Формат ответа: `{"error": {"code", "message", "details", "trace_id"}}`; `trace_id` совпадает с заголовком `X-Trace-ID` (см. [api.md](api.md#формат-ошибок-и-трассировка)).

## Связанные документы

- [api.md](api.md) — эндпоинты;
- [field-modules.md](field-modules.md) — модули полей;
- [architecture.md](architecture.md) — конфигурация и CLI.

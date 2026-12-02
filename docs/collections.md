# Коллекции, черновики и схема

Изменения структуры (коллекции, поля, меню, права) проходят через поток черновиков: `create → preview → apply | reject`. Реализация — `backend/crm_core/services/drafts.py`, симуляция схемы — `backend/crm_core/services/schema_sim.py`.

## Жизненный цикл черновика

1. **Создание** — `POST /api/drafts`. Операции нормализуются и валидируются. Статус `invalid`, если есть ошибки, иначе `pending`.
2. **Идемпотентность** — повтор `idempotency_key` с тем же payload (`payload_hash`) возвращает существующий черновик; с другим payload — `IDEMPOTENCY_CONFLICT`.
3. **Предпросмотр** — `GET /api/drafts/{id}/preview` строит diff и классификацию `additive` или `destructive`.
4. **Применение** — `POST /api/drafts/{id}/apply`. Деструктивный черновик без подтверждения отклоняется с `CONFIRMATION_REQUIRED` («Деструктивные изменения требуют подтверждения»). Уже применённый черновик возвращается повторно без изменений. Отклонённый черновик (`rejected`) → `DRAFT_STATE_CONFLICT`; черновик со статусом `invalid` → `VALIDATION_ERROR`. Попытки, включая отказ, пишутся в аудит.
5. **Отклонение** — `POST /api/drafts/{id}/reject`.

`base_version` вычисляется из целевых коллекций (`_derive_base_version`), если не передан явно. Если версия коллекции изменилась параллельно, возвращается `VERSION_CONFLICT`.

## Автоматический режим

Флаг `auto_mode` берётся из БД (`services/settings.py::get_auto_mode`, ключ `auto_mode`); при отсутствии записи — из ENV `CRM_AUTO_MODE`. Параметр `auto` в запросе переопределяет настройку.

Функция `_auto_apply` применяет черновик **только если** классификация `additive`, diff не пуст и ошибок предпросмотра нет. Деструктивные черновики остаются `pending` и требуют явного `apply` с подтверждением.

## Что считается деструктивным

В `schema_sim.py` помечены `destructive: True`:

- `field.remove` (операция `remove_field`);
- `field.type_change` (`update_field` с новым `type`);
- `collection.delete`.

Остальные виды — `collection.create`, `collection.update`, `menu.*`, `permission.*`, `field.add`, `field.rename`, `field.update` — `destructive: False`.

## Операции схемы

Поддерживаемые операции — `schema_sim.py::OP_MODELS`, включая `update_field` и `remove_field`, а также создание коллекций, полей, меню и прав. Тела описаны Pydantic-моделями в `schema_sim.py`. Конфигурация поля проверяется по `config_schema` его модуля (`ctx.registry.require(field_type)`); несоответствие отклоняется.

## Откат

`POST /api/collections/{slug}/rollback` доступен только суперадминистратору. Он **не применяет** откат: создаётся черновик через `drafts_service.create_rollback_draft` и возвращается его предпросмотр. Применение — отдельный `POST /api/drafts/{id}/apply` с обычными правилами подтверждения.

Снимки версий хранятся в `collection_versions` (`services/versions.py::write_version`). Список — `GET /api/collections/{slug}/versions`; версия не найдена → `NOT_FOUND`.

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

`services/records.py::build_record_model` строит Pydantic-модель коллекции с `extra="forbid"`; значения проверяются хуком модуля `registry.validate_value`. Неизвестное поле → «неизвестное поле». Частичное обновление (`PATCH`) сливает данные с существующей записью. Ошибки → `VALIDATION_ERROR` с `details.fields`.

Фильтры, поиск и сортировка списка записей — в [api.md](api.md#параметры-списка-записей).

## Аудит

`AuditLog` дописываемый: `before_update` и `before_delete` выбрасывают `AuditLogImmutableError` (`AUDIT_IMMUTABLE`). Чтение — `GET /api/audit`.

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
| `NOT_FOUND` | 404 | коллекция, запись, версия, пользователь не найдены |
| `METHOD_NOT_ALLOWED` | 405 | метод не поддерживается маршрутом |
| `VERSION_CONFLICT` | 409 | `base_version` устарел |
| `IDEMPOTENCY_CONFLICT` | 409 | тот же `idempotency_key` с другим payload |
| `NAME_CONFLICT` | 409 | дубликат имени (например, email пользователя) |
| `CONFIRMATION_REQUIRED` | 409 | деструктивный черновик без подтверждения |
| `INVALID_REFERENCE` | 409 | ссылка на несуществующую коллекцию |
| `DRAFT_STATE_CONFLICT` | 409 | недопустимый переход состояния черновика |
| `INTERNAL_ERROR` | 500 | прочие ошибки, без деталей в ответе |

Формат ответа: `{"error": {"code", "message", "details"}}`.

## Связанные документы

- [api.md](api.md) — эндпоинты;
- [field-modules.md](field-modules.md) — модули полей;
- [architecture.md](architecture.md) — конфигурация и CLI.

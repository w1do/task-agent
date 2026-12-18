# MCP-инструменты ЦРМ

Документ сгенерирован `crm-mcp docs generate` из реестра инструментов `mcp_server/crm_mcp/registry.py`. Версия сервера `0.1.0`, поддерживаемый диапазон ядра `>=0.1.0,<0.2.0`.

## Режимы работы

Режим задаёт `CRM_MCP_MODE`: `http` (по умолчанию, сервисы ядра вызываются через `CRM_CORE_URL`) или `embedded` (сервисы `crm_core` вызываются в процессе с ключом агента и его scopes). Оба режима реализуют один интерфейс `CrmService` и дают согласованный результат.

## Аутентификация и scopes

Входящие запросы принимают `X-CRM-Agent-Key`, `Authorization: Bearer` или `X-API-Key`. Ключ агента ограничен scopes: `records:read:<collection|*>`, `records:write:<collection|*>`, `records:delete:<collection|*>`, `schema:read`, `schema:draft`, `schema:apply`, `audit:read`, `admin:*`. Инструменты вне scope скрыты из `tools/list` и отклоняются при вызове с ошибкой `forbidden_scope` и `details.required_scope`; состав прав и скрытые инструменты возвращает `capabilities`.

## Пагинация

Все списки используют курсор `cursor` (значение `next_cursor` предыдущего ответа) и `limit` без `offset`. Ответы содержат `items`, `total`, `limit`, `next_cursor`.

## Общие ошибки

Каждый инструмент возвращает ошибки в конверте `{"error": {"code", "message", "details"}}`; общие коды: `VALIDATION_ERROR`, `NOT_FOUND`, `forbidden_scope`, `CORE_UNAVAILABLE`, `VERSION_MISMATCH`. Доменные коды ядра (`CONFIRMATION_REQUIRED`, `IDEMPOTENCY_CONFLICT`, `MODULE_REJECTED`, `VERSION_CONFLICT` и другие) передаются как есть. Ошибки формата аргументов также приходят как `VALIDATION_ERROR`.

## Инструменты

## `capabilities`

Что доступно ключу: scopes, режим работы, версия и список доступных и скрытых инструментов с причинами.

- Scope: не требуется
- Модуль: `capabilities`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `list_collections`

Список коллекций ЦРМ: slug, название, версия схемы и поля.

- Scope: `schema:read`
- Модуль: `collections`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `get_collection_schema`

Полная JSON-схема коллекции: поля, типы, конфигурация модулей, представление и версия.

- Scope: `schema:read`
- Модуль: `collections`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |

## `create_collection`

Создать коллекцию (раздел ЦРМ). Возвращает черновик и превью для применения. Поля задаются списком объектов FieldInput; тип поля должен быть активным модулем (см. list_modules). Пункт меню добавляется отдельно через upsert_menu_item.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `name` | `string` | да | — |
| `fields` | `array | null` | нет | — |
| `description` | `string | null` | нет | — |
| `icon` | `string | null` | нет | — |
| `view` | `object | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `update_collection`

Изменить название, описание, иконку или представление коллекции (черновик + превью).

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `name` | `string | null` | нет | — |
| `description` | `string | null` | нет | — |
| `icon` | `string | null` | нет | — |
| `view` | `object | null` | нет | — |
| `new_slug` | `string | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `rename_collection`

Переименовать коллекцию: сменить slug. Значения записей сохраняются; ссылки меню и права переходят на новый slug. Изменение аддитивное и применяется без подтверждения.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `new_slug` | `string` | да | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `delete_collection`

Удалить коллекцию вместе с её пунктами меню и записями. Деструктивно: применение требует apply_draft(confirm_destructive=true). Перед удалением снимается снапшот записей коллекции.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `add_field`

Добавить поле в коллекцию (черновик + превью). Тип поля — активный модуль поля.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `key` | `string` | да | — |
| `label` | `string` | да | — |
| `type` | `string` | да | — |
| `required` | `boolean` | нет | — |
| `config` | `object | null` | нет | — |
| `order` | `integer | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `update_field`

Изменить поле: ключ, подпись, тип, обязательность, конфигурацию или порядок. Смена типа поля деструктивна: применение требует confirm_destructive=true. Значения мигрирует обработчик модуля; несконвертируемые значения при подтверждении сохраняются в снапшоте и заменяются null с записью в аудит.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `key` | `string` | да | — |
| `new_key` | `string | null` | нет | — |
| `label` | `string | null` | нет | — |
| `type` | `string | null` | нет | — |
| `required` | `boolean | null` | нет | — |
| `config` | `object | null` | нет | — |
| `order` | `integer | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `rename_field`

Переименовать ключ поля и перенести значения записей на новый ключ. Изменение аддитивное: значения не теряются, подтверждение не требуется.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `key` | `string` | да | — |
| `new_key` | `string` | да | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `remove_field`

Удалить поле коллекции и ключ поля из записей. Деструктивно: применение требует confirm_destructive=true. Перед удалением снимается снапшот записей коллекции.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `key` | `string` | да | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `create_draft`

Создать черновик из операций или raw JSON и получить превью. Передайте ровно одно из operations/raw. Данные не меняются до apply_draft.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `operations` | `array | null` | нет | Список операций схемы (create_collection, add_field, ...) |
| `raw` | `string | null` | нет | Сырой JSON: массив операций или объект с ключом operations |
| `base_version` | `integer | null` | нет | Ожидаемая версия схемы коллекции для оптимистической блокировки |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `list_drafts`

Черновики изменений, новые сверху.

- Scope: `schema:read`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `status` | `string | null` | нет | Фильтр по статусу: pending, invalid, applied, rejected |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `get_draft`

Черновик по идентификатору: операции, ошибки, статус и результат.

- Scope: `schema:read`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `draft_id` | `integer` | да | — |

## `preview_draft`

Превью черновика: классификация, diff, предупреждения, ошибки и будущая схема.

- Scope: `schema:read`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `draft_id` | `integer` | да | — |

## `edit_draft`

Исправить черновик: заменить операции или raw JSON и пересчитать превью.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `draft_id` | `integer` | да | — |
| `operations` | `array | null` | нет | Новый список операций |
| `raw` | `string | null` | нет | Новый raw JSON с операциями |
| `note` | `string | null` | нет | — |

## `apply_draft`

Применить черновик. Деструктивные изменения требуют confirm_destructive=true. Перед деструктивными операциями (удаление поля или коллекции, смена типа поля) ядро снимает снапшот записей затронутой коллекции; смена типа мигрирует значения обработчиком модуля.

- Scope: `schema:apply`
- Модуль: `drafts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `draft_id` | `integer` | да | — |
| `confirm_destructive` | `boolean` | нет | Подтверждение деструктивных изменений (удаление, смена типа) |

## `reject_draft`

Отклонить черновик, не меняя данные.

- Scope: `schema:apply`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `draft_id` | `integer` | да | — |
| `reason` | `string | null` | нет | — |

## `generate_schema_from_text`

Сгенерировать черновик коллекции по текстовому запросу (поля, представление, пункт меню). Результат — черновик и превью; примените его через apply_draft после проверки.

- Scope: `schema:draft`
- Модуль: `drafts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `prompt` | `string` | да | — |
| `idempotency_key` | `string | null` | нет | — |

## `list_versions`

Версии схемы коллекции снимками — для истории и отката.

- Scope: `schema:read`
- Модуль: `collections`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `rollback_collection`

Создать черновик отката коллекции к выбранной версии; применяется через apply_draft. При применении схема восстанавливается из версии, а значения полей — из снапшота данных этой версии; если снапшота нет, превью предупреждает, что данные не восстановятся.

- Scope: `schema:draft`
- Модуль: `collections`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `version` | `integer` | да | Версия схемы, к которой откатываемся |

## `set_view`

Заменить описание представления коллекции (например, {"kind": "table"}).

- Scope: `schema:draft`
- Модуль: `navigation`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `view` | `object` | да | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `list_views`

Представления коллекции: свои и общие, с курсорной пагинацией.

- Scope: `views:read`
- Модуль: `views`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | Слаг коллекции |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `get_view`

Представление коллекции по идентификатору.

- Scope: `views:read`
- Модуль: `views`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | Слаг коллекции |
| `view_id` | `integer` | да | Идентификатор представления |

## `create_view`

Создать представление коллекции: table, kanban, calendar или cards. Конфигурация проверяется по схеме коллекции и правам на поля.

- Scope: `views:write`
- Модуль: `views`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | Слаг коллекции |
| `name` | `string` | да | Название |
| `kind` | `string` | нет | Вид: table, kanban, calendar или cards |
| `config` | `object | null` | нет | filters, sort, columns, group_by, date_field, card_fields |
| `shared` | `boolean` | нет | Общее представление; нужно право записи схемы |
| `is_default` | `boolean` | нет | Представление по умолчанию |

## `update_view`

Изменить представление: название, вид, конфигурацию, общий доступ или признак представления по умолчанию.

- Scope: `views:write`
- Модуль: `views`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | Слаг коллекции |
| `view_id` | `integer` | да | Идентификатор представления |
| `name` | `string | null` | нет | Новое название |
| `kind` | `string | null` | нет | Новый вид: table, kanban, calendar или cards |
| `config` | `object | null` | нет | Новая конфигурация: filters, sort, columns, group_by, date_field, card_fields |
| `shared` | `boolean | null` | нет | Общий доступ; нужно право записи схемы |
| `is_default` | `boolean | null` | нет | Представление по умолчанию |

## `delete_view`

Удалить представление коллекции.

- Scope: `views:write`
- Модуль: `views`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | Слаг коллекции |
| `view_id` | `integer` | да | Идентификатор представления |

## `get_navigation`

Меню, разделы и хлебные крошки, собранные ядром из метаданных.

- Scope: `schema:read`
- Модуль: `navigation`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `upsert_menu_item`

Создать или обновить пункт левого меню и привязать его к коллекции (черновик + превью).

- Scope: `schema:draft`
- Модуль: `navigation`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `label` | `string` | да | — |
| `collection` | `string | null` | нет | — |
| `icon` | `string | null` | нет | — |
| `order` | `integer | null` | нет | — |
| `parent` | `string | null` | нет | — |
| `menu_item_id` | `integer | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `delete_menu_item`

Удалить пункт меню (вместе с дочерними) по подписи или идентификатору.

- Scope: `schema:draft`
- Модуль: `navigation`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `label` | `string | null` | нет | — |
| `menu_item_id` | `integer | null` | нет | — |
| `idempotency_key` | `string | null` | нет | — |
| `note` | `string | null` | нет | — |

## `list_records`

Записи коллекции с фильтрами, поиском, сортировкой и курсорной пагинацией.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `filters` | `array | null` | нет | Фильтры key:op:value, op = eq\|ne\|contains\|gt\|gte\|lt\|lte |
| `q` | `string | null` | нет | Полнотекстовый поиск по данным записи |
| `sort` | `string | null` | нет | Сортировка: ключи через запятую, '-' — убывание |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |
| `expand` | `array | string | null` | нет | Поля-связи для раскрытия: ref, ref_many, lookup, rollup |

## `get_record`

Одна запись коллекции по идентификатору.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `expand` | `array | string | null` | нет | Поля-связи для раскрытия: ref, ref_many, lookup, rollup |

## `create_record`

Создать запись в коллекции; значения валидируются модулями полей.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `data` | `object` | да | — |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор с тем же ключом не создаёт дубль |

## `update_record`

Частично обновить запись: меняются только переданные поля.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `data` | `object` | да | — |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор с тем же ключом не меняет запись дважды |

## `delete_record`

Мягко удалить запись коллекции: она уходит в корзину и скрывается из списков. Требуется confirm=true; без него возвращается CONFIRMATION_REQUIRED.

- Scope: `records:delete:{collection}`
- Модуль: `records`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `confirm` | `boolean` | нет | Подтверждение удаления записи; обязательно true |

## `list_trash`

Записи корзины коллекции с фильтрами, поиском, сортировкой и курсорной пагинацией.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `filters` | `array | null` | нет | Фильтры key:op:value, op = eq\|ne\|contains\|gt\|gte\|lt\|lte |
| `q` | `string | null` | нет | Полнотекстовый поиск по данным записи |
| `sort` | `string | null` | нет | Сортировка: ключи через запятую, '-' — убывание |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |
| `expand` | `array | string | null` | нет | Поля-связи для раскрытия: ref, ref_many, lookup, rollup |

## `restore_record`

Восстановить запись из корзины; проверяются уникальность и ссылки.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |

## `purge_record`

Окончательно удалить запись из корзины; требуется confirm=true.

- Scope: `records:delete:{collection}`
- Модуль: `records`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `confirm` | `boolean` | нет | Подтверждение окончательного удаления записи |

## `record_versions`

История версий записи: значения до и после, автор, время, операция.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `rollback_record_version`

Откатить запись к версии; требуется confirm=true, значения проверяются схемой.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_id` | `integer` | да | — |
| `version` | `integer` | да | Версия записи для отката |
| `confirm` | `boolean` | нет | Подтверждение отката записи к версии |

## `aggregate_records`

Агрегации count/sum/avg/min/max по полям с фильтрами и группировкой.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `metrics` | `array | null` | нет | Метрики: count, count:поле, sum:поле, avg:поле, min:поле, max:поле |
| `group_by` | `string | null` | нет | Поле группировки; одно поле схемы |
| `bucket` | `string | null` | нет | Интервал для даты: day или month |
| `filters` | `array | null` | нет | Фильтры key:op:value, op = eq\|ne\|contains\|gt\|gte\|lt\|lte |
| `q` | `string | null` | нет | Полнотекстовый поиск по данным записи |

## `search_records`

Полнотекстовый поиск записей по одной или всем коллекциям одним запросом.

- Scope: `records:read:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `query` | `string` | да | — |
| `collections` | `array | null` | нет | Слаги коллекций; по умолчанию поиск по всем коллекциям |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `bulk_create_records`

Создать несколько записей одной операцией: mode=atomic все или ничего, mode=partial — отчёт по каждой.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `records` | `array<object>` | да | Список данных записей для создания |
| `mode` | `string` | нет | Режим: atomic — всё или ничего, partial — построчный отчёт |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности всей операции |

## `bulk_update_records`

Обновить несколько записей одной операцией: mode=atomic все или ничего, mode=partial — отчёт по каждой.

- Scope: `records:write:{collection}`
- Модуль: `records`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `items` | `array | null` | нет | Список объектов {id, data} для обновления |
| `records` | `array | null` | нет | Синоним items: список объектов {id, data} |
| `mode` | `string` | нет | Режим: atomic — всё или ничего, partial — построчный отчёт |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности всей операции |

## `bulk_delete_records`

Удалить несколько записей одной операцией: mode=atomic все или ничего, mode=partial — отчёт по каждой.

- Scope: `records:delete:{collection}`
- Модуль: `records`
- Деструктивный: да
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `slug` | `string` | да | — |
| `record_ids` | `array | null` | нет | Идентификаторы записей для удаления |
| `ids` | `array | null` | нет | Синоним record_ids: идентификаторы записей |
| `mode` | `string` | нет | Режим: atomic — всё или ничего, partial — построчный отчёт |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности всей операции |

## `list_contacts`

Контакты с поиском, фильтрами и курсорной пагинацией.

- Scope: `crm:contacts:read`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `q` | `string | null` | нет | Поиск по имени, email и телефону |
| `company_id` | `integer | null` | нет | Компания контакта |
| `owner` | `string | null` | нет | Владелец контакта |
| `tag` | `string | null` | нет | Тег контакта |
| `trash` | `boolean` | нет | Показать удалённые контакты |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_contact`

Контакт по идентификатору.

- Scope: `crm:contacts:read`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `contact_id` | `integer` | да | Идентификатор контакта |

## `create_contact`

Создать контакт; значения валидируются ядром.

- Scope: `crm:contacts:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля контакта |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не создаёт дубль |

## `update_contact`

Частично обновить контакт.

- Scope: `crm:contacts:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `contact_id` | `integer` | да | Идентификатор контакта |
| `data` | `object` | да | Изменяемые поля контакта |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не меняет дважды |

## `delete_contact`

Мягко удалить контакт; требуется confirm=true.

- Scope: `crm:contacts:write`
- Модуль: `crm_contacts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `contact_id` | `integer` | да | Идентификатор контакта |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `restore_contact`

Восстановить контакт из корзины.

- Scope: `crm:contacts:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `contact_id` | `integer` | да | Идентификатор контакта |

## `list_companies`

Компании с поиском, фильтрами и курсорной пагинацией.

- Scope: `crm:companies:read`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `q` | `string | null` | нет | Поиск по названию, домену, email и телефону |
| `owner` | `string | null` | нет | Владелец компании |
| `tag` | `string | null` | нет | Тег компании |
| `trash` | `boolean` | нет | Показать удалённые компании |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_company`

Компания по идентификатору.

- Scope: `crm:companies:read`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `company_id` | `integer` | да | Идентификатор компании |

## `create_company`

Создать компанию.

- Scope: `crm:companies:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля компании |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не создаёт дубль |

## `update_company`

Частично обновить компанию.

- Scope: `crm:companies:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `company_id` | `integer` | да | Идентификатор компании |
| `data` | `object` | да | Изменяемые поля компании |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не меняет дважды |

## `delete_company`

Мягко удалить компанию; требуется confirm=true.

- Scope: `crm:companies:write`
- Модуль: `crm_contacts`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `company_id` | `integer` | да | Идентификатор компании |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `restore_company`

Восстановить компанию из корзины.

- Scope: `crm:companies:write`
- Модуль: `crm_contacts`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `company_id` | `integer` | да | Идентификатор компании |

## `list_pipelines`

Воронки со стадиями, порядком и правилами переходов.

- Scope: `crm:pipelines:read`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `trash` | `boolean` | нет | Показать удалённые воронки |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_pipeline`

Воронка по идентификатору со стадиями и переходами.

- Scope: `crm:pipelines:read`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |

## `create_pipeline`

Создать воронку со стадиями и правилами переходов.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля воронки и стадии |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не создаёт дубль |

## `update_pipeline`

Изменить название, воронку по умолчанию или правила переходов.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |
| `data` | `object` | да | Изменяемые поля воронки |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_pipeline`

Мягко удалить воронку; требуется confirm=true.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `create_pipeline_stage`

Добавить стадию в воронку.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |
| `data` | `object` | да | Поля стадии |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `update_pipeline_stage`

Изменить стадию воронки: порядок, тип, вероятность, обязательные поля.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |
| `stage_id` | `integer` | да | Идентификатор стадии |
| `data` | `object` | да | Изменяемые поля стадии |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_pipeline_stage`

Удалить стадию воронки; требуется confirm=true.

- Scope: `crm:pipelines:write`
- Модуль: `crm_pipelines`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer` | да | Идентификатор воронки |
| `stage_id` | `integer` | да | Идентификатор стадии |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `list_deals`

Сделки с поиском, фильтрами и курсорной пагинацией.

- Scope: `crm:deals:read`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `q` | `string | null` | нет | Поиск по названию и описанию |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `stage_id` | `integer | null` | нет | Стадия |
| `contact_id` | `integer | null` | нет | Контакт |
| `company_id` | `integer | null` | нет | Компания |
| `owner` | `string | null` | нет | Владелец |
| `status` | `string | null` | нет | Статус: open, won, lost |
| `tag` | `string | null` | нет | Тег |
| `trash` | `boolean` | нет | Показать удалённые сделки |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_deal`

Сделка по идентификатору.

- Scope: `crm:deals:read`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |

## `create_deal`

Создать сделку; сумма в минорных единицах и валюта.

- Scope: `crm:deals:write`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля сделки |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не создаёт дубль |

## `update_deal`

Частично обновить сделку.

- Scope: `crm:deals:write`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |
| `data` | `object` | да | Изменяемые поля сделки |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_deal`

Мягко удалить сделку; требуется confirm=true.

- Scope: `crm:deals:write`
- Модуль: `crm_deals`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `restore_deal`

Восстановить сделку из корзины.

- Scope: `crm:deals:write`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |

## `change_deal_stage`

Перевести сделку на другую стадию по правилам воронки.

- Scope: `crm:deals:write`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |
| `stage_id` | `integer` | да | Целевая стадия |
| `lost_reason` | `string | null` | нет | Причина проигрыша для стадии типа lost |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `deal_stage_history`

История стадий сделки со временем в стадии.

- Scope: `crm:deals:read`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `deal_id` | `integer` | да | Идентификатор сделки |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `aggregate_deals`

Сводка сделок: количество и сумма по статусам.

- Scope: `crm:deals:read`
- Модуль: `crm_deals`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `stage_id` | `integer | null` | нет | Стадия |
| `owner` | `string | null` | нет | Владелец |
| `status` | `string | null` | нет | Статус сделки |

## `list_tasks`

Задачи с выборками all, mine, overdue, today.

- Scope: `crm:tasks:read`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `view` | `string | null` | нет | Выборка: all, mine, overdue, today |
| `assignee` | `string | null` | нет | Исполнитель |
| `status` | `string | null` | нет | Статус: open, done, cancelled |
| `priority` | `string | null` | нет | Приоритет: low, normal, high |
| `contact_id` | `integer | null` | нет | Контакт |
| `company_id` | `integer | null` | нет | Компания |
| `deal_id` | `integer | null` | нет | Сделка |
| `q` | `string | null` | нет | Поиск по названию и описанию |
| `trash` | `boolean` | нет | Показать удалённые задачи |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_task`

Задача по идентификатору с напоминаниями.

- Scope: `crm:tasks:read`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `task_id` | `integer` | да | Идентификатор задачи |

## `create_task`

Создать задачу; можно задать срок и напоминание remind_at.

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля задачи |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности: повтор не создаёт дубль |

## `update_task`

Обновить задачу, статус или напоминание.

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `task_id` | `integer` | да | Идентификатор задачи |
| `data` | `object` | да | Изменяемые поля задачи |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_task`

Мягко удалить задачу; требуется confirm=true.

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `task_id` | `integer` | да | Идентификатор задачи |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `restore_task`

Восстановить задачу из корзины.

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `task_id` | `integer` | да | Идентификатор задачи |

## `list_reminders`

Напоминания задач.

- Scope: `crm:tasks:read`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `task_id` | `integer | null` | нет | Задача |
| `status` | `string | null` | нет | Статус: pending, sent, cancelled |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `create_reminder`

Создать напоминание задачи (канал in_app).

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля напоминания |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_reminder`

Отменить напоминание задачи; требуется confirm=true.

- Scope: `crm:tasks:write`
- Модуль: `crm_tasks`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `reminder_id` | `integer` | да | Идентификатор напоминания |
| `confirm` | `boolean` | нет | Подтверждение отмены |

## `list_timeline`

Лента активностей сущности с курсорной пагинацией.

- Scope: `crm:timeline:read`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `add_activity`

Добавить активность: звонок, письмо, встреча или заметка.

- Scope: `crm:timeline:write`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `data` | `object` | да | Поля активности |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `list_comments`

Комментарии сущности с упоминаниями.

- Scope: `crm:timeline:read`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `add_comment`

Добавить комментарий; @упоминания создают уведомления.

- Scope: `crm:timeline:write`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `data` | `object` | да | Текст комментария и автор |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `list_notifications`

Уведомления пользователя.

- Scope: `crm:timeline:read`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `recipient` | `string | null` | нет | Получатель; * — все уведомления |
| `unread` | `boolean` | нет | Только непрочитанные |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `mark_notification_read`

Отметить уведомление прочитанным.

- Scope: `crm:timeline:write`
- Модуль: `crm_timeline`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `notification_id` | `integer` | да | Идентификатор уведомления |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `upload_attachment`

Загрузить вложение к контакту, компании, сделке или задаче (base64).

- Scope: `crm:attachments:write`
- Модуль: `crm_attachments`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип сущности: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `filename` | `string` | да | Имя файла с расширением |
| `content_base64` | `string` | да | Содержимое файла в base64 |
| `content_type` | `string | null` | нет | MIME-тип файла |

## `list_attachments`

Вложения сущности с курсорной пагинацией.

- Scope: `crm:attachments:read`
- Модуль: `crm_attachments`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип сущности: contact, company, deal, task |
| `entity_id` | `integer` | да | Идентификатор сущности |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `delete_attachment`

Удалить вложение; требуется confirm=true.

- Scope: `crm:attachments:write`
- Модуль: `crm_attachments`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `attachment_id` | `integer` | да | Идентификатор вложения |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `create_attachment_download_link`

Подписанная ссылка на скачивание вложения с ограничением по времени.

- Scope: `crm:attachments:read`
- Модуль: `crm_attachments`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `attachment_id` | `integer` | да | Идентификатор вложения |

## `import_start`

Запустить импорт CSV/XLSX контактов, компаний или сделок с маппингом.

- Scope: `crm:imports:write`
- Модуль: `crm_import_export`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип сущности: contact, company, deal |
| `filename` | `string` | да | Имя файла .csv или .xlsx |
| `content_base64` | `string` | да | Содержимое файла в base64 |
| `mapping` | `object` | да | Маппинг колонок на поля сущности |
| `mode` | `string | null` | нет | Режим: create или upsert |
| `upsert_key` | `string | null` | нет | Ключ upsert: email, phone или external_id |
| `dry_run` | `boolean` | нет | Проверить без записи |

## `import_status`

Статус и построчный отчёт ошибок задачи импорта.

- Scope: `crm:imports:read`
- Модуль: `crm_import_export`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `import_id` | `integer` | да | Идентификатор задачи импорта |

## `export`

Экспорт выборки контактов, компаний или сделок в CSV или XLSX.

- Scope: `crm:imports:read`
- Модуль: `crm_import_export`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип сущности: contact, company, deal |
| `format` | `string` | нет | Формат: csv или xlsx |
| `q` | `string | null` | нет | Поиск |
| `owner` | `string | null` | нет | Владелец |
| `tag` | `string | null` | нет | Тег |
| `company_id` | `integer | null` | нет | Компания |
| `contact_id` | `integer | null` | нет | Контакт |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `stage_id` | `integer | null` | нет | Стадия |
| `status` | `string | null` | нет | Статус сделки |

## `find_duplicates`

Поиск дублей контактов или компаний по нормализованным ключам.

- Scope: `crm:dedup:read`
- Модуль: `crm_dedup`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | нет | Тип сущности: contact или company |
| `threshold` | `number` | нет | Порог схожести имён |

## `merge_duplicates`

Слить дубль с переносом связей; требуется confirm=true.

- Scope: `crm:dedup:write`
- Модуль: `crm_dedup`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`, `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string` | да | Тип сущности: contact или company |
| `primary_id` | `integer` | да | Основная запись |
| `duplicate_id` | `integer` | да | Запись-дубль |
| `field_rules` | `object | null` | нет | Правила полей: field -> primary или duplicate |
| `confirm` | `boolean` | нет | Подтверждение слияния |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `list_merges`

История слияний дублей.

- Scope: `crm:dedup:read`
- Модуль: `crm_dedup`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `entity_type` | `string | null` | нет | Тип сущности |
| `entity_id` | `integer | null` | нет | Идентификатор записи |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `list_webhooks`

Подписки на вебхуки с курсорной пагинацией.

- Scope: `crm:webhooks:read`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_webhook`

Подписка на вебхук по идентификатору.

- Scope: `crm:webhooks:read`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `webhook_id` | `integer` | да | Идентификатор подписки |

## `create_webhook`

Создать подписку на вебхук; секрет показывается один раз.

- Scope: `crm:webhooks:write`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля подписки: name, url, events |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `update_webhook`

Изменить подписку на вебхук.

- Scope: `crm:webhooks:write`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `webhook_id` | `integer` | да | Идентификатор подписки |
| `data` | `object` | да | Изменяемые поля подписки |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_webhook`

Удалить подписку на вебхук; требуется confirm=true.

- Scope: `crm:webhooks:write`
- Модуль: `crm_webhooks`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `webhook_id` | `integer` | да | Идентификатор подписки |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `list_webhook_deliveries`

Журнал доставок вебхуков: статус, код, длительность, попытки.

- Scope: `crm:webhooks:read`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `subscription_id` | `integer | null` | нет | Подписка |
| `event_id` | `integer | null` | нет | Событие outbox |
| `status` | `string | null` | нет | Статус доставки |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `retry_webhook_delivery`

Повторить неудачную доставку вебхука.

- Scope: `crm:webhooks:write`
- Модуль: `crm_webhooks`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `delivery_id` | `integer` | да | Идентификатор доставки |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `list_automations`

Правила автоматизаций «триггер → условие → действие».

- Scope: `crm:automations:read`
- Модуль: `crm_automations`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `trigger_event` | `string | null` | нет | Событие-триггер |
| `enabled` | `boolean | null` | нет | Только включённые или выключенные |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `get_automation`

Правило автоматизации по идентификатору.

- Scope: `crm:automations:read`
- Модуль: `crm_automations`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `automation_id` | `integer` | да | Идентификатор автоматизации |

## `create_automation`

Создать правило автоматизации.

- Scope: `crm:automations:write`
- Модуль: `crm_automations`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `data` | `object` | да | Поля: name, trigger_event, conditions, actions |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `update_automation`

Изменить правило автоматизации.

- Scope: `crm:automations:write`
- Модуль: `crm_automations`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `automation_id` | `integer` | да | Идентификатор автоматизации |
| `data` | `object` | да | Изменяемые поля автоматизации |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `delete_automation`

Удалить правило автоматизации; требуется confirm=true.

- Scope: `crm:automations:write`
- Модуль: `crm_automations`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `automation_id` | `integer` | да | Идентификатор автоматизации |
| `confirm` | `boolean` | нет | Подтверждение удаления |

## `list_automation_runs`

Журнал запусков автоматизаций.

- Scope: `crm:automations:read`
- Модуль: `crm_automations`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `automation_id` | `integer | null` | нет | Автоматизация |
| `status` | `string | null` | нет | Статус запуска |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `report_funnel`

Отчёт по воронке: стадии, конверсия, время в стадии.

- Scope: `crm:reports:read`
- Модуль: `crm_reports`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `owner` | `string | null` | нет | Владелец |
| `date_from` | `string | null` | нет | Дата начала ISO |
| `date_to` | `string | null` | нет | Дата конца ISO |

## `report_conversion`

Конверсия сделок по периодам.

- Scope: `crm:reports:read`
- Модуль: `crm_reports`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `bucket` | `string` | нет | Интервал: day, week, month |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `owner` | `string | null` | нет | Владелец |
| `date_from` | `string | null` | нет | Дата начала ISO |
| `date_to` | `string | null` | нет | Дата конца ISO |

## `report_revenue`

Выручка по периодам и валютам в минорных единицах.

- Scope: `crm:reports:read`
- Модуль: `crm_reports`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `bucket` | `string` | нет | Интервал: day, week, month |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `owner` | `string | null` | нет | Владелец |
| `date_from` | `string | null` | нет | Дата начала ISO |
| `date_to` | `string | null` | нет | Дата конца ISO |

## `report_managers`

Отчёт по менеджерам: сделки, победы и суммы по валютам.

- Scope: `crm:reports:read`
- Модуль: `crm_reports`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `pipeline_id` | `integer | null` | нет | Воронка |
| `date_from` | `string | null` | нет | Дата начала ISO |
| `date_to` | `string | null` | нет | Дата конца ISO |

## `report_overdue_tasks`

Просроченные открытые задачи.

- Scope: `crm:reports:read`
- Модуль: `crm_reports`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `assignee` | `string | null` | нет | Исполнитель |
| `limit` | `integer` | нет | — |

## `list_jobs`

Статистика фоновой очереди, задачи и dead-letter.

- Scope: `crm:jobs:read`
- Модуль: `task_queue`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `status` | `string | null` | нет | Статус: queued, running, succeeded, failed, dead |
| `kind` | `string | null` | нет | Вид задачи |
| `cursor` | `string | null` | нет | Курсор следующей страницы |
| `limit` | `integer` | нет | — |

## `retry_job`

Повторить задачу из dead-letter.

- Scope: `crm:jobs:write`
- Модуль: `task_queue`
- Деструктивный: нет
- Ошибки: `IDEMPOTENCY_CONFLICT`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `job_id` | `integer` | да | Идентификатор задачи |
| `idempotency_key` | `string | null` | нет | Ключ идемпотентности |

## `list_migrations`

Фоновые миграции записей: статус, прогресс и ошибки задач.

- Scope: `admin:*`
- Модуль: `migrations`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `status` | `string | null` | нет | Статус: pending, running, completed или failed |
| `collection` | `string | null` | нет | Слаг коллекции |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `list_modules`

Реестр модулей полей: активные типы полей, версии, конфигурация и отклонённые модули.

- Scope: `schema:read`
- Модуль: `modules`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `rescan_modules`

Пересканировать каталог модулей полей и обновить реестр в ядре.

- Scope: `admin:*`
- Модуль: `modules`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `confirm` | `boolean` | нет | Подтверждение пересканирования каталога модулей |

## `register_module`

Зарегистрировать модуль поля по имени каталога и вернуть его статус.

- Scope: `admin:*`
- Модуль: `modules`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `name` | `string` | да | — |
| `confirm` | `boolean` | нет | Подтверждение регистрации модуля |

## `trust_module`

Подтвердить доверие модулю поля по текущему хэшу файлов.

- Scope: `admin:*`
- Модуль: `modules`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `name` | `string` | да | — |
| `confirm` | `boolean` | нет | Подтверждение доверия модулю |

## `list_users`

Пользователи ЦРМ с их правами на разделы.

- Scope: `admin:*`
- Модуль: `users`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `create_user`

Создать пользователя ЦРМ; по умолчанию без прав на разделы.

- Scope: `admin:*`
- Модуль: `users`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `email` | `string` | да | — |
| `password` | `string` | да | — |
| `display_name` | `string | null` | нет | — |
| `is_superadmin` | `boolean` | нет | — |

## `grant_access`

Выдать пользователю доступ к разделу: чтение и/или запись.

- Scope: `admin:*`
- Модуль: `users`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `collection` | `string` | да | — |
| `user_id` | `integer | null` | нет | — |
| `email` | `string | null` | нет | — |
| `can_read` | `boolean` | нет | — |
| `can_write` | `boolean` | нет | — |

## `revoke_access`

Отозвать у пользователя доступ к разделу.

- Scope: `admin:*`
- Модуль: `users`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `collection` | `string` | да | — |
| `user_id` | `integer | null` | нет | — |
| `email` | `string | null` | нет | — |

## `get_audit_log`

Неизменяемый журнал аудита: актор, операция, цель, результат, причина отказа.

- Scope: `audit:read`
- Модуль: `audit`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `actor_type` | `string | null` | нет | agent или user |
| `actor_id` | `string | null` | нет | — |
| `operation` | `string | null` | нет | — |
| `result` | `string | null` | нет | success или failure |
| `target` | `string | null` | нет | — |
| `since` | `string | null` | нет | ISO-дата/время начала выборки |
| `until` | `string | null` | нет | ISO-дата/время конца выборки |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `get_settings`

Текущие настройки ядра: авторежим и версии.

- Scope: не требуется
- Модуль: `settings`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `set_auto_mode`

Включить или выключить авторежим применения аддитивных черновиков.

- Scope: `admin:*`
- Модуль: `settings`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `enabled` | `boolean` | да | — |

## `backup_list`

Список резервных копий базы данных, новые сверху.

- Scope: `admin:*`
- Модуль: `backups`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `cursor` | `string | null` | нет | Курсор следующей страницы из next_cursor предыдущего ответа |
| `limit` | `integer` | нет | — |

## `backup_create`

Создать резервную копию базы данных и вернуть её метаданные.

- Scope: `admin:*`
- Модуль: `backups`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `backup_verify`

Проверить резервную копию восстановлением во временную базу и сверить таблицы и миграции.

- Scope: `admin:*`
- Модуль: `backups`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `backup_id` | `string` | да | — |

## `backup_restore`

Восстановить базу из резервной копии. Без confirm=true возвращает CONFIRMATION_REQUIRED.

- Scope: `admin:*`
- Модуль: `backups`
- Деструктивный: да
- Ошибки: `CONFIRMATION_REQUIRED`

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `backup_id` | `string` | да | — |
| `confirm` | `boolean` | нет | Подтверждение восстановления базы; обязательно true |

## `whoami`

Кто выполняет запрос: тип актора, ключ и его scopes; для ключа агента возвращает перечень разрешённых операций.

- Scope: не требуется
- Модуль: `project`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `describe_project`

Описание проекта: версия ядра, коллекции, модули полей, настройки и правила изменений.

- Scope: `schema:read`
- Модуль: `project`
- Деструктивный: нет
- Ошибки: —

Параметры: нет.

## `search_docs`

Поиск по документации проекта (docs/*.md, AGENTS.md) и каталогу ядра. Если документации нет (например, сервис развёрнут без репозитория), возвращается пустой список совпадений без ошибки.

- Scope: не требуется
- Модуль: `project`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `query` | `string` | да | Строка поиска (без учёта регистра) |
| `limit` | `integer` | нет | — |

## `get_catalog`

Автокаталог коллекций, полей и модулей, собранный ядром из метаданных.

- Scope: `schema:read`
- Модуль: `project`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `markdown` | `boolean` | нет | — |

## `check_skill_compatibility`

Проверить совместимость skill-пакета с этим сервером MCP и его ядром. Аргументы — значения skill_version и core_version из manifest.json пакета. Совместимо, если совпадает major (при major 0 — ещё и minor): skill_version против версии сервера, core_version против версии ядра; ядро должно попадать в поддерживаемый диапазон. При несовместимости — ошибка SKILL_VERSION_MISMATCH с деталями {skill, server, core}, при недоступном ядре — CORE_UNAVAILABLE.

- Scope: не требуется
- Модуль: `skill`
- Деструктивный: нет
- Ошибки: —

| Параметр | Тип | Обязательный | Описание |
| --- | --- | --- | --- |
| `skill_version` | `string` | да | — |
| `core_version` | `string` | да | — |

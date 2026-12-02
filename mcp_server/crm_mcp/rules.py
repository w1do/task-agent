"""Project rules rendered to agents through resources and prompts."""

from __future__ import annotations

DATA_MODEL_MD = """# Модель данных ЦРМ

ЦРМ строится из метаданных: коллекции, поля и меню хранятся в базе, а разделы админки и навигация
генерируются из них. Вся бизнес-логика, валидация и миграции живут в ядре (FastAPI); MCP-сервер —
тонкая обёртка над HTTP API ядра и ничего не пишет в базу напрямую.

## Коллекция

`slug` (латиница, `^[a-z][a-z0-9-]*$`), `name`, `description`, `icon`, `view` (описание представления,
например `{"kind": "table"}`), `schema_version` и список полей. Из коллекции генерируется раздел
админки и хлебные крошки; пункт левого меню — отдельная сущность (`upsert_menu_item`).

## Поле

`key` (`^[a-z][a-z0-9_]*$`), `label`, `type` (= имя модуля поля из реестра `crm://modules`),
`required`, `config` (конфигурация модуля, проверяется по его `config_schema`) и `order`.
Поле без зарегистрированного активного модуля создать нельзя: сначала `list_modules`/`register_module`.

## Запись

JSON-объект, ключи — `key` полей коллекции. Значения нормализуются и валидируются модулем поля
(например, телефон, статус, число). Список записей поддерживает:

- `filters` в формате `key:op:value`, где `op` — `eq`, `ne`, `contains`, `gt`, `gte`, `lt`, `lte`;
- полнотекстовый `q` по данным записи;
- `sort` — список ключей через запятую, `-` перед ключом означает убывание (`-created_at`);
- `limit` (максимум 200) и `offset`.

## Черновик

Любая мутация схемы — это черновик со списком операций:

| Операция | Назначение |
|---|---|
| `create_collection` | создать коллекцию (slug, name, description, icon, view, fields) |
| `update_collection` | изменить name/description/icon |
| `delete_collection` | удалить коллекцию и её пункты меню |
| `add_field` | добавить поле (key, label, type, required, config, order) |
| `update_field` | изменить поле (new_key, label, type, required, config, order) |
| `remove_field` | удалить поле |
| `set_view` | заменить описание представления |
| `upsert_menu_item` | создать/обновить пункт меню (label, collection, icon, order, parent, id) |
| `delete_menu_item` | удалить пункт меню и его детей (label или id) |
| `set_permission` | выдать доступ пользователю (slug, user_email, can_read, can_write) |

Конвейер: `create_draft` или `generate_schema_from_text` → `preview_draft` → `apply_draft`.
Черновик можно править (`edit_draft`) или отклонить (`reject_draft`). Превью содержит
`classification` (`additive` / `destructive` / `invalid`), `diff`, `warnings`, `errors` и предложенное
состояние схемы.
"""

SAFE_CHANGES_MD = """# Правила безопасных изменений схемы

## Конвейер

1. Прочитайте текущее состояние: `get_collection_schema`, `list_collections`, `describe_project`.
2. Подготовьте черновик: `generate_schema_from_text` (по тексту запроса) или `create_draft` с
   операциями/`raw` JSON.
3. Проверьте `preview_draft`: `classification`, `diff`, `warnings`, `errors`.
4. Примените `apply_draft` (для деструктивных изменений — с `confirm_destructive=true`) или
   отклоните `reject_draft`.
5. Проверьте результат: `get_navigation`, `get_collection_schema`, `list_records`.

## Аддитивные изменения

Применяются без потери данных; в авторежиме (`auto_mode=true`) ядро применяет их сразу, и tool
возвращает `applied: true` с результатом.

- создание коллекции с новым slug;
- добавление и переименование полей (значения переносятся на новый ключ);
- изменение подписи, конфигурации и порядка поля без смены типа;
- изменение name/description/icon и представления (`set_view`);
- пункты меню и выдачи прав.

## Деструктивные изменения

Требуют явного подтверждения `apply_draft(confirm_destructive=true)`; иначе ядро вернёт
`CONFIRMATION_REQUIRED` с предупреждениями.

- удаление коллекции (`delete_collection`) — пропадают раздел, меню и записи;
- удаление поля с данными (`remove_field`);
- смена типа поля (`update_field` с другим `type`) — миграция может обнулить значения;
- повторное создание коллекции с занятым slug — заменяет существующую.

## Версии и параллельные изменения

- Черновик фиксирует `base_version` — версию схемы коллекции на момент создания.
- Если схема изменилась параллельно, `apply_draft` вернёт `VERSION_CONFLICT`; перечитайте схему и
  создайте новый черновик.
- История хранится в `list_versions`; `rollback_collection` создаёт черновик отката, который
  применяется отдельным `apply_draft`.

## Идемпотентность

`idempotency_key` защищает от дублей: повторный вызов с тем же ключом и тем же payload возвращает
существующий черновик, другой payload с тем же ключом даёт `IDEMPOTENCY_CONFLICT`.

## Аудит

Каждая мутация и каждая неуспешная попытка пишутся в неизменяемый журнал: `get_audit_log`
(актор `agent`, операция, цель, результат).
"""

SAFE_CHANGE_RULES: tuple[str, ...] = (
    "Все изменения схемы идут через черновик: create_draft/generate_schema_from_text → "
    "preview_draft → apply_draft.",
    "Авторежим применяет только аддитивные черновики без ошибок; деструктивные всегда "
    "требуют confirm_destructive=true.",
    "Деструктивно: удаление коллекции, удаление поля с данными, смена типа поля, "
    "замена существующей коллекции.",
    "Аддитивно: новая коллекция, новое/переименованное поле, подписи и конфиг без смены "
    "типа, меню и права.",
    "base_version защищает от параллельных мутаций: конфликт возвращается как VERSION_CONFLICT.",
    "idempotency_key защищает повторные вызовы агента от дублей черновиков.",
    "Любая мутация и отказ попадают в неизменяемый журнал аудита (get_audit_log).",
)

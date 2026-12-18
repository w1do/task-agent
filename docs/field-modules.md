# Модули полей

Тип поля коллекции — это модуль. Модуль — каталог в `field_modules/<name>/` с двумя файлами:

- `manifest.json` — описание, проверяется моделью `backend/crm_core/fields/manifest.py::ModuleManifest`;
- `module.py` — реализация (проверка значений, сериализация, функции миграций).

Загрузка — `services/modules.py::load_registry` → `ModuleRegistry.load(..., trusted_hashes=..., allowed_roots=...)` (каталог задаётся `CRM_FIELD_MODULES_DIR`, по умолчанию `../field_modules`; разрешённые корни — `CRM_FIELD_MODULES_ALLOWLIST`, пусто — только сам каталог). Состояние регистрации хранится в таблице `module_registrations` вместе с `sha256` файла `module.py`; доверенные хэши — в `module_trusts` (`ModuleTrust`).

## Манифест

Поля `ModuleManifest` (`extra="forbid"`, лишние ключи отклоняются):

| Поле | Тип | Правило |
|---|---|---|
| `name` | строка | `^[a-z][a-z0-9_]*$`, не длиннее 64 |
| `version` | строка | semver |
| `core_compat` | строка | диапазон semver, например `>=0.1.0 <1.0.0` |
| `title` | строка | 1–200 символов |
| `description` | строка | по умолчанию пусто |
| `input_component` | строка | имя компонента ввода в интерфейсе, 1–200 символов |
| `config_schema` | объект | JSON Schema настроек поля |
| `value_schema` | объект | JSON Schema значения |
| `ui_schema` | объект | необязательное описание виджета ввода и отображения: `widget`, `props`, `list_cell`, `filter` |
| `migrations` | список | см. ниже |

Совместимость с ядром проверяется `is_core_compatible(core_version)`. `core_version` — `CORE_VERSION` из `backend/crm_core/config.py` (сейчас `0.1.0`).

### Миграции

Элемент `migrations` (`ModuleMigration`):

- `handler` — имя функции в `module.py` (`^[A-Za-z_][A-Za-z0-9_]*$`);
- `from_module` — имя модуля-источника или `null`;
- `from_version`, `to_version` — semver или `"*"` (по умолчанию `"*"`);
- `description` — текст.

Модуль также может объявить в `module.py` необязательную функцию `migrate_value(old_type, new_type, value)`: она вызывается при смене типа поля на этот модуль и возвращает мигрированное значение; для неподдерживаемой пары или значения выбрасывает `ValueError`. Функция имеет приоритет над декларативными `migrations` манифеста. Если ни функции, ни подходящей миграции манифеста нет, смена типа не обнуляет значения молча: без подтверждения `apply` отклоняется, при подтверждении значения сохраняются в снапшоте и заменяются `null` с записью в аудит.

## `ui_schema`

Необязательная секция `ui_schema` манифеста (`backend/crm_core/fields/manifest.py::UiSchema`, `extra="forbid"`) описывает, как поле рисовать в интерфейсе и какие значения получать динамически:

- `widget` — обязательный виджет из фиксированного набора: `text`, `textarea`, `number`, `money`, `date`, `datetime`, `select`, `multiselect`, `checkbox`, `phone`, `email`, `url`, `status`, `ref`, `ref_many`, `readonly`, `color`, `json`; неизвестный виджет делает манифест невалидным и модуль `rejected`;
- `props` — объект свойств виджета (по умолчанию `{}`);
- `list_cell` — как показывать значение в таблице: строка или объект;
- `filter` — тип фильтра в списке (`select`, `number`, `ref` и т.п.), строка до 64 символов.

`module.py` может объявить необязательный хук `ui_schema(config) -> dict` для значений, зависящих от настроек поля: `props.options` у `status`, `widget: textarea` у `text` с `multiline`, `props.target` у `ref`/`ref_many`. Хук возвращает частичный объект; результат объединяется с манифестом (вложенный `props` сливается) и проверяется той же моделью `UiSchema` при регистрации модуля: падение хука, не-объект или неизвестный виджет → модуль `rejected` с причиной.

`GET /api/collections/{slug}`, `GET /api/collections`, навигация и каталог отдают у каждого поля `ui_schema` — результат слияния манифеста и хука для текущей конфигурации поля (`registry.ui_schema(type, config)`), с учётом скрытия полей правами: скрытые поля в ответ не входят. `crm catalog` включает `ui_schema` в JSON-поля и модули и колонку «Виджет» в Markdown. Встроенные модули объявляют `ui_schema` в манифестах.

## Изоляция, allowlist и доверие

- Каталог модуля обязан находиться внутри разрешённых корней (`CRM_FIELD_MODULES_ALLOWLIST`; пусто — `CRM_FIELD_MODULES_DIR`), проверка идёт по `resolve()` и отсекает symlink-выход за allowlist.
- Перед исполнением `module.py` проверяется AST (`fields/registry.py::validate_module_source`): разрешены импорты только безопасного набора (`typing`, `re`, `math`, `datetime`, `decimal`, `json`, `collections`, `functools`, `itertools`, `statistics`, `numbers`, `enum`, `dataclasses`, `unicodedata`, `string`, `__future__`), запрещены относительные импорты, импорт `os`, `sys`, `subprocess`, `socket`, `importlib`, `ctypes`, `builtins`, `pathlib`, `shutil`, `pickle`, `http`, `urllib`, `multiprocessing`, `threading`, `asyncio` и других модулей вне allowlist, обращения к dunder-атрибутам и вызовы `eval`, `exec`, `compile`, `open`, `__import__`, `input`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`.
- Исполнение идёт с ограниченным `__builtins__` (безопасные функции и типы, `__import__` подменён на импорт только из allowlist).
- В `GET /api/modules` и `GET /api/modules/registrations` у модуля есть `sha256` (`module.py`) и `manifest_sha256` (`manifest.json`). В `module_trusts` хранятся оба хэша.
- Статусы: `active` — модуль доверен и прошёл проверки; `untrusted_changed` — новый модуль или изменились файлы, `module.py` не импортируется; `rejected` — ошибка манифеста, совместимости, AST или хуков.
- `POST /api/modules/rescan?confirm=true`, `POST /api/modules/{name}/register?confirm=true` и `POST /api/modules/{name}/trust?confirm=true` требуют суперадминистратора (или scope `admin:*`) и `confirm=true`; без подтверждения — `409 CONFIRMATION_REQUIRED`. `rescan` и `register` помечают новые/изменённые модули `untrusted_changed`, `trust` записывает текущие хэши в `module_trusts` и только после этого модуль становится `active`.
- `crm init` (`services/modules.py::bootstrap_module_trust`) при первичной инициализации доверяет валидным модулям из каталога по текущим хэшам.
- MCP: `rescan_modules(confirm=true)`, `register_module(name, confirm=true)`, `trust_module(name, confirm=true)`.

## Ограничения ядра в `config`

Кроме настроек модуля, `config` поля может содержать общие ограничения ядра, которые проверяются `backend/crm_core/fields/constraints.py` и `services/records.py::validate_payload`: `unique` (логическое), `default` (значение проверяется модулем), `computed` (строка-выражение: ссылки на поля, числа, строки, `+ - * /`, конкатенация `+`/`&`/`..`/`||`/`~`, скобки; парсер без `eval`), `max_length` (целое ≥ 1, проверяется до вызова модуля). Эти ключи объявлены в `config_schema` встроенных манифестов; `required` остаётся отдельным свойством поля. Строгая проверка `required` считает пустыми пробельные строки и пустые `list`/`dict`. Preview предупреждает `FIELD_CONSTRAINT_VIOLATION` при добавлении `unique`/`required` к коллекции с нарушающими записями.

## Модули связей: `ref`, `ref_many`, `lookup`, `rollup`

Модули связей хранят идентификаторы записей в JSON-полях `ref` (целое число или `null`) и `ref_many` (список целых чисел) и вычисляют значения при чтении. Настройки проверяются `services/schema_sim.py` при добавлении или изменении поля: целевая коллекция должна существовать, а для `lookup` и `rollup` — существовать поле-ссылка и поле-источник в целевой коллекции; ошибка попадает в ошибки preview черновика (`INVALID_REFERENCE` для отсутствующей коллекции, `VALIDATION_ERROR` для неверной конфигурации).

| Модуль | Настройки `config` | Значение |
|---|---|---|
| `ref` | `target` (slug целевой коллекции), `on_delete`: `restrict` (по умолчанию), `set_null`, `cascade`; общие ограничения ядра | id одной записи целевой коллекции; при записи проверяется существование и отсутствие мягкого удаления |
| `ref_many` | `target`, `on_delete`; общие ограничения ядра | список id записей целевой коллекции; дубликаты удаляются, каждая ссылка проверяется при записи |
| `lookup` | `ref` — ключ локального поля `ref`/`ref_many`, `field` — ключ поля целевой коллекции; только чтение | значение поля связанной записи (для `ref_many` — список значений) |
| `rollup` | `function`: `count`, `sum`, `min`, `max`, `avg`; `field` — поле-источник; `ref` — локальное поле `ref_many`/`ref` или, вместе с `target`, ключ обратного поля-ссылки в целевой коллекции; альтернативно `reverse` + `target` | агрегат по активным связанным записям; `count` не требует `field` |

`lookup` и `rollup` — поля только для чтения: их значения не хранятся в JSON и отклоняются при передаче в создание/обновление записи (`поле только для чтения`). Они вычисляются при сериализации записи пакетными запросами; `ref` и `ref_many` раскрываются в ответе в секции `expanded` при `include`/`expand` (см. [api.md](api.md#параметры-списка-записей)). Пример конфигурации `rollup` по обратной связи: коллекция «Компании» с полем `{ "function": "sum", "field": "amount", "ref": "company", "target": "deals" }`, где `deals.company` — поле `ref` на «Компании».

Ссылочная целостность при удалении записи выполняется в сервисе записей в той же транзакции по правилу `on_delete` поля-ссылки: `restrict` запрещает удаление (`RECORD_IN_USE` с перечнем ссылающихся записей), `set_null` очищает значения ссылающихся полей, `cascade` мягко удаляет связанные записи; каждое затронутое изменение пишется в аудит и историю версий записи. Правила описаны в [collections.md](collections.md#связи-и-удаление-записей).

## Миграция значений при смене типа

При `field.type_change` (`update_field` с новым `type`; переименование — `rename_field` / `field.rename`) ядро ищет обработчик у целевого модуля: сначала `migrate_value(old_type, new_type, value)` из `module.py`, затем миграцию из `migrations` манифеста. Результат проверяется валидатором нового типа и его `config_schema`. Встроенные модули поддерживают разумные пары: `text -> number`, `number -> text`, `text -> status`, строковые модули (`text`, `status`, `phone`, `first_name`, `last_name`) друг в друга и из числа. Несконвертируемые значения перечисляются в предупреждении preview (`non_convertible_count`, `non_convertible_ids`) и в аудите `field.type_change`.

## Пример: модуль `status`

`field_modules/status/manifest.json` (фрагмент, полностью — в файле):

```json
{
  "name": "status",
  "version": "1.0.0",
  "core_compat": ">=0.1.0 <1.0.0",
  "title": "Статус",
  "description": "Значение из фиксированного списка вариантов сделки",
  "input_component": "StatusSelect",
  "config_schema": {
    "type": "object",
    "required": ["options"],
    "properties": {
      "options": {
        "type": "array",
        "minItems": 1,
        "items": {
          "type": "object",
          "required": ["value"],
          "properties": {
            "value": { "type": "string" },
            "label": { "type": "string" },
            "color": { "type": "string" }
          },
          "additionalProperties": false
        }
      }
    },
    "additionalProperties": false
  },
  "value_schema": { "type": ["string", "null"] },
  "migrations": []
}
```

Настройка `options` задаётся при объявлении поля в черновике; конфигурация, не соответствующая `config_schema`, отклоняется.

## Существующие модули

В `field_modules/` сейчас: `text`, `number`, `status`, `phone`, `first_name`, `last_name`, `requisites`, `ref`, `ref_many`, `lookup`, `rollup`. Каждый — `manifest.json` и `module.py`. Каталог `crm catalog` перечисляет все активные модули, включая модули связей, и выводит настройки полей коллекций.

## Как добавить модуль

1. Создать `field_modules/<name>/manifest.json` по таблице выше; `name` должен совпадать с именем каталога.
2. Создать `field_modules/<name>/module.py` с функциями, на которые ссылаются `migrations[].handler` (если миграции есть).
3. Пересканировать каталог: `POST /api/modules/rescan?confirm=true` (суперадминистратор). Новый или изменённый модуль получит `untrusted_changed` и не исполнится.
4. Подтвердить доверие текущим хэшам: `POST /api/modules/{name}/trust?confirm=true` (или `crm-mcp` `trust_module(name, confirm=true)`); после этого модуль `active`. Для встроенных модулей репозитория это делает `crm init`.
5. Список активных и отклонённых — `GET /api/modules`. Модуль, не прошедший проверку AST/манифеста/хуков, попадает в `rejected`; `trust` и `register` для него возвращают `MODULE_REJECTED`.

Сервис синхронизации — `backend/crm_core/services/modules.py` (`sync_registrations`, `rescan`, `register_one`, `trust_module`, `bootstrap_module_trust`, `list_payload`), реестр — `backend/crm_core/fields/registry.py`.

## Подключение компонента ввода на фронтенде

Значение `input_component` из манифеста передаётся в интерфейс через `module.input_component` у поля коллекции (`backend/crm_core/services/collections.py`, L41), а `ui_schema` (`widget`, `props`, `list_cell`, `filter`) — через `ui_schema` поля. На фронтенде `resolveFieldComponent` (`frontend/src/fields/registry.ts`) выбирает компонент по `ui_schema.widget` из динамического реестра виджетов (`registerWidget`), а при отсутствии `ui_schema` — по `input_component`, имени модуля и типу поля. Статического списка компонентов по имени модуля больше нет — реестр виджетов динамический.

Встроенные виджеты реестра (18): `text`, `textarea`, `number`, `money`, `date`, `datetime`, `select`, `multiselect`, `checkbox`, `phone`, `email`, `url`, `status`, `ref`, `ref_many`, `readonly`, `color`, `json`. Компоненты лежат в `frontend/src/fields/components/`; форма ввода рендерит их через `frontend/src/fields/FieldInput.tsx`, ячейку таблицы — `frontend/src/components/records/FieldValue.tsx` по `ui_schema.list_cell`, а редактор представлений строит условия фильтра по полям с `ui_schema.filter` и операторам типа фильтра (`frontend/src/views/FilterBuilder.tsx`).

Чтобы модуль поля получил свой компонент ввода:

1. В `manifest.json` объявить `ui_schema.widget` из встроенного набора виджетов и `input_component` для fallback. Для нового визуального виджета зарегистрировать компонент в `frontend/src/fields/registry.ts` через `registerWidget(name, Component)` (или добавить его в `defaultWidgets`); `name` должен совпадать с `ui_schema.widget`.
2. Реализовать компонент с пропсами `FieldInputProps` (`frontend/src/fields/types.ts`: `field`, `value`, `onChange`, `disabled`, `id`, `error`) в `frontend/src/fields/components/`.
3. Для неизвестного виджета или `input_component` используется `TextField`, `resolveFieldComponent` возвращает `known: false`, а `FieldInput` показывает предупреждение «Неизвестный компонент ввода «…» — используется текстовое поле».

Тесты реестра — `frontend/src/fields/__tests__/registry.test.tsx`, тест редактора представлений с фильтрами по `ui_schema.filter` — `frontend/src/views/__tests__/view-editor.test.tsx`; запуск: `pnpm vitest --run` из `frontend/`.

## Связанные документы

- [collections.md](collections.md) — поля в черновиках и валидация записей;
- [api.md](api.md#модули-полей--apimodulespy-префикс-apimodules) — эндпоинты модулей;
- [architecture.md](architecture.md#фронтенд-frontend) — фронтенд и реестр компонентов ввода.

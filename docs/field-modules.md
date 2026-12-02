# Модули полей

Тип поля коллекции — это модуль. Модуль — каталог в `field_modules/<name>/` с двумя файлами:

- `manifest.json` — описание, проверяется моделью `backend/crm_core/fields/manifest.py::ModuleManifest`;
- `module.py` — реализация (проверка значений, сериализация, функции миграций).

Загрузка — `ctx.registry.load(settings.resolved_field_modules_dir)` (каталог задаётся `CRM_FIELD_MODULES_DIR`, по умолчанию `../field_modules`). Состояние регистрации хранится в таблице `module_registrations`.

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
| `migrations` | список | см. ниже |

Совместимость с ядром проверяется `is_core_compatible(core_version)`. `core_version` — `CORE_VERSION` из `backend/crm_core/config.py` (сейчас `0.1.0`).

### Миграции

Элемент `migrations` (`ModuleMigration`):

- `handler` — имя функции в `module.py` (`^[A-Za-z_][A-Za-z0-9_]*$`);
- `from_module` — имя модуля-источника или `null`;
- `from_version`, `to_version` — semver или `"*"` (по умолчанию `"*"`);
- `description` — текст.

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

В `field_modules/` сейчас: `text`, `number`, `status`, `phone`, `first_name`, `last_name`, `requisites`. Каждый — `manifest.json` и `module.py`.

## Как добавить модуль

1. Создать `field_modules/<name>/manifest.json` по таблице выше; `name` должен совпадать с именем каталога.
2. Создать `field_modules/<name>/module.py` с функциями, на которые ссылаются `migrations[].handler` (если миграции есть).
3. Проверить загрузку: `POST /api/modules/rescan` (суперадминистратор) или `crm init`. Список активных и отклонённых — `GET /api/modules`.
4. Модуль, не прошедший проверку, попадает в `rejected`; регистрация одного модуля через `POST /api/modules/{name}/register` при статусе, отличном от `active`, возвращает `MODULE_REJECTED`.

Сервис синхронизации — `backend/crm_core/services/modules.py` (`sync_registrations`, `rescan`, `register_one`, `list_payload`).

## Подключение компонента ввода на фронтенде

Значение `input_component` из манифеста передаётся в интерфейс через `module.input_component` у поля коллекции (`backend/crm_core/services/collections.py`, L41). На фронтенде `resolveFieldComponent` (`frontend/src/fields/registry.ts`) ищет компонент в `fieldRegistry` по этому имени.

Чтобы модуль получил свой компонент ввода:

1. Указать в `manifest.json` `input_component` — имя, которое будет ключом реестра (например, `MyField`).
2. Реализовать компонент с пропсами `FieldInputProps` (`frontend/src/fields/types.ts`: `field`, `value`, `onChange`, `disabled`, `id`, `error`) в `frontend/src/fields/components/`.
3. Добавить запись в `fieldRegistry` (`frontend/src/fields/registry.ts`): `MyField: MyField`. Для поддержки имени модуля без `input_component` — добавить алиас `<name>: MyField` и строку в `canonicalNames`.
4. Пока компонент не зарегистрирован, поле отображается текстовым вводом с предупреждением «Неизвестный компонент ввода «MyField» — используется текстовое поле».

Тесты реестра — `frontend/src/fields/__tests__/registry.test.tsx`; запуск: `pnpm test --run` из `frontend/`.

## Связанные документы

- [collections.md](collections.md) — поля в черновиках и валидация записей;
- [api.md](api.md#модули-полей--apimodulespy-префикс-apimodules) — эндпоинты модулей;
- [architecture.md](architecture.md#фронтенд-frontend) — фронтенд и реестр компонентов ввода.

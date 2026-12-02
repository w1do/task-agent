# HTTP API

Все маршруты — FastAPI-приложение `crm_core` (`backend/crm_core/main.py`, фабрика `create_app`, точка входа `crm_core.main:app`). Список роутеров — `backend/crm_core/api/__init__.py` (`ROUTERS`).

## Аутентификация

Два способа, проверка в `backend/crm_core/api/deps.py::get_principal`:

| Способ | Заголовок | Кто |
|---|---|---|
| JWT | `Authorization: Bearer <token>` | человек-пользователь |
| Ключ агента | `X-CRM-Agent-Key: <CRM_MCP_API_KEY>` | агент, всегда суперадминистратор |

Если передан `X-CRM-Agent-Key`, он сравнивается через `hmac.compare_digest`; при неверном ключе возвращается `401`. Иначе обязателен Bearer-токен.

Получить токен:

```bash
curl -s -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"<CRM_SUPERADMIN_PASSWORD>"}'
```

Текущий пользователь: `GET /api/auth/me`.

## Формат ошибок

Ошибки приводятся к виду `{"error": {"code", "message", "details"}}` (`main.py::_register_error_handlers`):

- `CrmError` — код и статус из исключения (коды — в [collections.md](collections.md#коды-ошибок));
- `RequestValidationError` → `422`, `VALIDATION_ERROR`, `details.errors`;
- HTTP-ошибки → `401 UNAUTHORIZED`, `403 FORBIDDEN`, `404 NOT_FOUND`, `405 METHOD_NOT_ALLOWED`;
- прочее → `500 INTERNAL_ERROR` (без деталей в ответе).

## Эндпоинты

### Служебные
- `GET /api/meta` — метаданные ядра (`api/meta.py`).
- `GET /api/catalog` — каталог коллекций, полей и модулей (JSON); `GET /api/catalog.md` — тот же каталог в Markdown (`api/catalog.py`).
- `GET /api/navigation` — меню, разделы и хлебные крошки, строятся из данных (`services/navigation.py`). Ответ: `{"menu", "sections", "warnings"}`. Пункты меню и разделы содержат флаги `can_read` и `can_write` по правам текущего пользователя; группы меню без коллекции — `can_read: true`, `can_write: false`; без ограничения прав оба флага `true`. Хлебная крошка раздела ведёт на `/c/{slug}`, группа — на `/`, корень — `{"label": "Главная", "href": "/"}`. Пункты меню со ссылкой на несуществующую коллекцию не отдаются, а попадают в `warnings` с кодом `INVALID_REFERENCE`.
- `GET /api/audit` — журнал аудита (только чтение, `api/audit.py`).

### Коллекции — `api/collections.py`
- `GET /api/collections`
- `GET /api/collections/{slug}`
- `GET /api/collections/{slug}/versions`
- `POST /api/collections/{slug}/rollback` — только суперадминистратор; создаёт черновик, не применяет его (см. [collections.md](collections.md#откат)).

### Записи — `api/records.py`
- `GET /api/collections/{slug}/records` — список с фильтрами, поиском, сортировкой и пагинацией (ниже).
- `POST /api/collections/{slug}/records` → `201`
- `GET /api/collections/{slug}/records/{record_id}`
- `PATCH /api/collections/{slug}/records/{record_id}` — частичное обновление (поля сливаются с существующей записью).
- `PUT /api/collections/{slug}/records/{record_id}`
- `DELETE /api/collections/{slug}/records/{record_id}` → `204`

#### Параметры списка записей

Реализация — `backend/crm_core/api/records.py::list_records` и `services/records.py::list_records`.

| Параметр | Значение по умолчанию | Описание |
|---|---|---|
| `filter` (повторяется) | — | условие в формате `key:op:value` |
| `q` | — | полнотекстовый поиск по данным записи (на PostgreSQL — `tsvector`, иначе `LIKE` без учёта регистра) |
| `sort` | `id` по возрастанию | список ключей через запятую; префикс `-` — по убыванию |
| `limit` | `50` | минимум `1`, максимум `200` (`MAX_LIMIT`) |
| `offset` | `0` | сдвиг, отрицательные значения приводятся к `0` |

Операторы фильтра (`FILTER_OPERATORS`): `eq`, `ne`, `contains`, `gt`, `gte`, `lt`, `lte`. Для полей числовых модулей сравнение численное, для остальных — текстовое; `contains` не зависит от регистра. Неизвестное поле, оператор или нечисловое значение для числового поля → `VALIDATION_ERROR` с перечнем допустимых значений в `details`.

Сортировка: системные ключи `id`, `created_at`, `updated_at` (`SYSTEM_SORT_KEYS`) или поля коллекции. Неизвестный ключ → `VALIDATION_ERROR`.

Ответ: `{"items": [...], "total": N, "limit": L, "offset": O}`.

Пример:

```bash
curl -s "http://localhost:8000/api/collections/deals/records?filter=amount:gte:1000&filter=status:eq:won&sort=-amount&limit=20" \
  -H "Authorization: Bearer $TOKEN"
```

> Имена `deals`, `amount`, `status` — примеры; реальные ключи см. `GET /api/collections/{slug}`.

### Черновики — `api/drafts.py` (префикс `/api/drafts`)
- `POST /api/drafts` → `201` — создать черновик; поддерживаются `base_version`, `idempotency_key`, `note`, `auto`.
- `GET /api/drafts` — список с полем `total`, которое равно реальному числу черновиков с учётом фильтра `status` (`count_drafts`); `GET /api/drafts/{draft_id}`
- `GET /api/drafts/{draft_id}/preview` — предпросмотр с классификацией `additive` / `destructive`.
- `PATCH /api/drafts/{draft_id}`
- `POST /api/drafts/{draft_id}/apply` — тело с подтверждением деструктивных изменений (см. [collections.md](collections.md#жизненный-цикл-черновика)).
- `POST /api/drafts/{draft_id}/reject`

### Схема — `api/schema.py` (префикс `/api/schema`)
- `POST /api/schema/generate` → `201` — черновик по текстовому описанию; только суперадминистратор (`access.require_superadmin`). Тело: `prompt`, опционально `idempotency_key`. Ответ: `{"draft", "preview"}`. Эвристика без LLM, см. `services/schema_gen.py`.

### Пользователи — `api/users.py` (префикс `/api/users`)
Все операции — только суперадминистратор (`access.require_superadmin`).
- `GET /api/users`, `POST /api/users` → `201`, `GET /api/users/{user_id}`
- `PUT /api/users/{user_id}/permissions` — тело: `collection` (slug), `can_read`, `can_write`. При `can_write` без `can_read` чтение включается автоматически.
- `DELETE /api/users/{user_id}/permissions/{slug}` → `204`

Создание пользователя: `password` не короче 8 символов (`MIN_PASSWORD_LENGTH`), `email` нормализуется в нижний регистр, дубликат → `NAME_CONFLICT`.

### Модули полей — `api/modules.py` (префикс `/api/modules`)
- `GET /api/modules` — каталог модулей и списки `active` / `rejected`.
- `GET /api/modules/registrations` — состояние из таблицы `module_registrations`.
- `POST /api/modules/rescan` — перечитать каталог с диска и синхронизировать БД.
- `POST /api/modules/{name}/register` — перечитать каталог и вернуть статус одного модуля; отклонённый модуль → `MODULE_REJECTED`.

### Настройки — `api/settings.py` (префикс `/api/settings`)
- `GET /api/settings`, `PUT /api/settings`

## Примеры

Создать запись (JWT):

```bash
curl -s -X POST http://localhost:8000/api/collections/<slug>/records \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '<тело записи по схеме коллекции>'
```

Тот же запрос от агента — вместо Bearer передаётся `-H "X-CRM-Agent-Key: $CRM_MCP_API_KEY"`.

> Тело записи валидируется Pydantic-моделью, которую строит `services/records.py::build_record_model` по полям коллекции; неизвестные поля отклоняются. Точные поля — из `GET /api/collections/{slug}`.

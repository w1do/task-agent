# Skill-пакет агента

Skill-пакет — набор файлов для стороннего агента (Claude Code, Codex или произвольный каталог), описывающий текущий MCP-сервер: инструменты, модули полей, способ подключения и версии. Пакет собирается из живых метаданных ядра и сервера (`mcp_server/crm_mcp/skill/build.py`), поэтому отражает текущее поведение, а не ручное описание.

Команды доступны через `crm-mcp skill` (точка входа пакета `crm-mcp`, `mcp_server/crm_mcp/cli.py`). Все команды требуют заданного `CRM_MCP_API_KEY` и доступа к метаданным ядра: в режиме `CRM_MCP_MODE=http` (по умолчанию) — запущенного ядра по `CRM_CORE_URL`, в режиме `CRM_MCP_MODE=embedded` — сервисов `crm_core` в процессе с настроенной базой (см. [mcp-tools.md](mcp-tools.md#переменные-окружения)).

```bash
cd mcp_server
uv run crm-mcp skill build                       # сборка в <CRM_SKILL_DIST_DIR>/crm-agent (по умолчанию dist/skill/crm-agent)
uv run crm-mcp skill install --agent claude-code # установка (сборка выполняется внутри)
uv run crm-mcp skill check                       # проверка совместимости
```

### Режимы сервисного слоя

| Переменная | По умолчанию | Поведение |
|---|---|---|
| `CRM_MCP_MODE` | `http` | `http` — MCP-сервер ходит в ядро по HTTP через `core_client.py`; `embedded` — вызывает сервисы `crm_core` в процессе с сессией и `Principal` ключа агента |
| `CRM_MCP_DISABLED_MODULES` | пусто | выключенные модули инструментов через запятую; инструменты скрыты из `tools/list` и `capabilities` с причиной `module_disabled` |

Обе реализации следуют одному интерфейсу `CrmService`; сборка skill-пакета, `list-tools` и `skill check` работают в обоих режимах. `SKILL.md` и `reference/tools.md` перечисляют доступные инструменты и коды ошибок (`forbidden_scope`, `CONFIRMATION_REQUIRED`, `IDEMPOTENCY_CONFLICT`, `MODULE_DISABLED`, `CONFIG_ERROR`, `CORE_UNAVAILABLE`, `VERSION_MISMATCH`); полная документация инструментов — [MCP.md](../MCP.md).

## Состав пакета

Сборка (`build.py::render_files`) создаёт каталог с файлами:

| Файл | Содержимое (`skill/render.py`) |
|---|---|
| `SKILL.md` | описание навыка для агента |
| `reference/tools.md` | список MCP-инструментов и их схемы входа |
| `reference/field-modules.md` | доступные модули полей и их статус |
| `mcp/claude-code/.mcp.json` | конфигурация подключения для Claude Code |
| `mcp/codex/config.toml` | конфигурация подключения для Codex |
| `manifest.json` | метаданные пакета (см. ниже) |

Путь по умолчанию — `<CRM_SKILL_DIST_DIR>/crm-agent`; при неустановленной переменной это `<repo>/dist/skill/crm-agent` (`build.py::package_dir`, `config.py::resolved_skill_dist_dir`). Каталог `dist/` игнорируется git (`.gitignore`).

### Каталог сборки: `CRM_SKILL_DIST_DIR`

| Переменная | По умолчанию | Поведение |
|---|---|---|
| `CRM_SKILL_DIST_DIR` | `<repo>/dist/skill` | корень сборки; пакет пишется в `<dir>/crm-agent` |
| `CRM_SKILL_AUTOBUILD` | `1` | `0`, `false`, `no`, `off` отключают автосборку при старте `serve` |

- Относительный путь в `CRM_SKILL_DIST_DIR` считается от корня репозитория (`REPO_ROOT`), абсолютный используется как есть.
- Пустое значение (`CRM_SKILL_DIST_DIR=`) означает значение по умолчанию.
- Переменная влияет на: `skill build` без `--out`, путь по умолчанию в `skill check` (без `--path`) и на автосборку при `serve`.
- `skill install` не использует `CRM_SKILL_DIST_DIR`: он собирает манифест напрямую (`install.py` → `build_manifest`) и ставит пакет в каталог, заданный `--agent`/`--scope`/`--dest`.
- Значения `.env.example`: `# CRM_SKILL_DIST_DIR=` и `# CRM_SKILL_AUTOBUILD=1` закомментированы — оба действуют по умолчанию.

### Манифест

`manifest.json` содержит:

- `skill_name` — `crm-agent`;
- `skill_version` — версия сервера (`SERVER_VERSION`, сейчас `0.1.0`);
- `core_version` — версия ядра из `GET /api/meta` на момент сборки;
- `supported_core` — диапазон поддерживаемых версий ядра;
- `mcp` — имя сервера, транспорт `streamable-http`, URL эндпоинта, заголовок `X-CRM-Agent-Key` и имя переменной `CRM_MCP_API_KEY` (сам ключ в пакет не попадает); ключ — scoped-ключ агента, его права (`scopes`) возвращает инструмент `whoami()`; вне scope — ошибка `forbidden_scope`;
- `tools` — имя, описание и `input_schema` каждого MCP-инструмента (включая `whoami`, `trust_module`; у `rescan_modules`/`register_module`/`trust_module` есть `confirm`);
- `field_modules` — имя, версия, статус и `input_component` модулей из `GET /api/modules`;
- `built_at` — время сборки;
- `content_hash` — sha256 по путям и содержимому файлов пакета, без `built_at`.

## Сборка: `skill build`

`build_package` (`build.py`) собирает манифест, рендерит файлы и записывает их в `--out` (по умолчанию `<CRM_SKILL_DIST_DIR>/crm-agent`). Существующие файлы перезаписываются на месте; атомарной замены здесь нет.

```bash
uv run crm-mcp skill build
uv run crm-mcp skill build --out /tmp/crm-agent-skill
```

Вывод: путь пакета, версии `skill` и `ядро`, число инструментов и первые 12 символов `content_hash`.

При старте `crm-mcp serve` выполняется best-effort сборка в путь по умолчанию (`cli.py::_rebuild_skill_package`), если `CRM_SKILL_AUTOBUILD` не отключён. Ошибка сборки не останавливает сервер — пишется предупреждение в лог.

## Установка: `skill install`

`install_package` (`install.py`) выполняет сборку, проверку совместимости и атомарную замену каталога установки.

```bash
uv run crm-mcp skill install --agent claude-code                  # ~/.claude/skills/crm-agent
uv run crm-mcp skill install --agent claude-code --scope project  # ./.claude/skills/crm-agent (от текущего каталога)
uv run crm-mcp skill install --agent codex                        # ~/.codex/skills/crm-agent
uv run crm-mcp skill install --agent dir --dest /path/to/skills/crm-agent
```

| Аргумент | Значения | По умолчанию | Примечание |
|---|---|---|---|
| `--agent` | `claude-code`, `codex`, `dir` | — (обязателен) | `dir` требует `--dest` |
| `--scope` | `user`, `project` | `user` | `codex` поддерживает только `user`; при `project` — ошибка |
| `--dest` | путь | — | каталог установки для `--agent dir` |

Порядок работы:

1. Сборка манифеста из живого ядра и сервера.
2. Проверка совместимости (`compat.py::evaluate`): major-версии должны совпадать; при major `0` совпадает и minor. Версия ядра должна входить в `supported_core`. При несовместимости — ошибка `SKILL_VERSION_MISMATCH` (код выхода 3), установка не выполняется.
3. Запись во временный каталог `.crm-agent.new-<token>` рядом с целевым, затем переименование старого каталога в `.old-<token>`, переименование нового на место и удаление старого. При сбое старая версия восстанавливается.

Обновление — повторный запуск той же команды: существующий каталог заменяется целиком. Функция `installed_version` читает `skill_version` из уже установленного `manifest.json` (используется при выводе результата).

## Проверка: `skill check`

`check_package` (`check.py`) читает `manifest.json` из пакета и сравнивает его с текущим сервером и ядром. Ничего не записывает.

```bash
uv run crm-mcp skill check                         # <CRM_SKILL_DIST_DIR>/crm-agent (по умолчанию dist/skill/crm-agent)
uv run crm-mcp skill check --path /path/to/crm-agent
```

Вывод — JSON с полями `compatible`, `skill`, `server`, `core`, `supported_core`, `checks` (`skill_vs_server`, `core_vs_live_core`) и `environment`.

## Коды ошибок и выхода

Ошибки выводятся как JSON `{"error": {"code", "message", "details"}}` в stdout (`cli.py::_skill`).

| Код выхода | Код ошибки | Причина |
|---|---|---|
| `0` | — | успех |
| `1` | `SKILL_ERROR` | прочая ошибка |
| `2` | `SKILL_PACKAGE_INVALID` | нет или повреждён `manifest.json`, неизвестный `--agent`/`--scope`, не задан `--dest` |
| `3` | `SKILL_VERSION_MISMATCH` | версия пакета несовместима с сервером или ядром |
| `4` | `CORE_UNAVAILABLE` | ядро недоступно |

Если `CRM_MCP_API_KEY` не задан, команды завершаются кодом `2` с сообщением без вывода ключа (`cli.py::_load_settings`).

## Связанные документы

- [mcp-tools.md](mcp-tools.md) — запуск сервера, аутентификация, инструменты;
- [architecture.md](architecture.md) — ядро и переменные окружения;
- [README.md](README.md) — оглавление.
</content>

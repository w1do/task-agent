from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES: tuple[str, ...] = (
    "README.md",
    "ARCHITECTURE.md",
    "STRUCTURE.md",
    "MAP.md",
    "MCP.md",
    "docs/backup.md",
)

README_LINKS: tuple[str, ...] = (
    "ARCHITECTURE.md",
    "STRUCTURE.md",
    "MAP.md",
    "docs/README.md",
    "docs/backup.md",
)

README_COMMANDS: tuple[str, ...] = (
    "uv run crm init",
    "uv run crm-mcp serve",
    "pnpm dev",
)

ARCHITECTURE_HEADINGS: tuple[str, ...] = (
    "## Сервисы",
    "## Потоки данных",
    "## База данных и миграции",
    "## Переменные окружения",
    "## Логирование и трассировка",
    "## Проверка состояния",
    "## Бэкапы",
    "## Деплой",
    "## CI",
)

BACKUP_MARKERS: tuple[str, ...] = (
    "crm backup",
    "/api/backups",
    "backup_create",
    "backup_restore",
    "backup_list",
    "CRM_BACKUP_KEEP",
    "CRM_BACKUP_ENCRYPTION_KEY",
    "CRM_BACKUP_SCHEDULER_ENABLED",
)

CHECKED_PATH_PREFIXES: tuple[str, ...] = (
    "backend/",
    "mcp_server/",
    "frontend/",
    "field_modules/",
    "scripts/",
    "docs/",
    "openspec/",
    ".github/",
)

PATH_TOKEN = re.compile(r"`([^`\n]+)`")
LINK_TOKEN = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def link_targets(text: str) -> list[str]:
    targets: list[str] = []
    for raw in LINK_TOKEN.findall(text):
        target = raw.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        targets.append(target)
    return targets


def relative_target(target: str) -> str:
    clean = target.split("#", 1)[0].strip()
    if clean.startswith("./"):
        clean = clean[2:]
    return clean


def check_required_files(problems: list[str]) -> None:
    for name in REQUIRED_FILES:
        if not (ROOT / name).is_file():
            problems.append(f"нет обязательного файла: {name}")


def check_readme(problems: list[str]) -> None:
    path = ROOT / "README.md"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    first = lines[0] if lines else ""
    if not first.startswith("# ") or "crm-agent" not in first:
        problems.append("README.md: первая строка должна быть заголовком с crm-agent")
    if "task-agent" in text:
        problems.append("README.md: осталось имя task-agent")
    for command in README_COMMANDS:
        if command not in text:
            problems.append(f"README.md: нет команды быстрого старта: {command}")
    targets = {relative_target(target) for target in link_targets(text)}
    for required in README_LINKS:
        if required not in targets:
            problems.append(f"README.md: нет ссылки на {required}")


def check_architecture(problems: list[str]) -> None:
    path = ROOT / "ARCHITECTURE.md"
    if not path.is_file():
        return
    lines = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    for heading in ARCHITECTURE_HEADINGS:
        if heading not in lines:
            problems.append(f"ARCHITECTURE.md: нет раздела {heading}")


def check_backup_doc(problems: list[str]) -> None:
    path = ROOT / "docs" / "backup.md"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    for marker in BACKUP_MARKERS:
        if marker not in text:
            problems.append(f"docs/backup.md: нет упоминания {marker}")


def markdown_documents() -> list[Path]:
    names = ("README.md", "ARCHITECTURE.md", "STRUCTURE.md", "MAP.md")
    documents = [ROOT / name for name in names if (ROOT / name).is_file()]
    docs_dir = ROOT / "docs"
    if docs_dir.is_dir():
        documents.extend(sorted(docs_dir.glob("*.md")))
    return documents


def check_links(problems: list[str]) -> None:
    for path in markdown_documents():
        text = path.read_text(encoding="utf-8")
        for target in link_targets(text):
            clean = relative_target(target)
            if not clean or clean.startswith(("http://", "https://", "mailto:")):
                continue
            if (path.parent / clean).resolve().exists():
                continue
            problems.append(f"{path.relative_to(ROOT)}: битая ссылка {target}")


def starts_with_checked_prefix(token: str) -> bool:
    for prefix in CHECKED_PATH_PREFIXES:
        if token == prefix.rstrip("/") or token.startswith(prefix):
            return True
    return False


def check_paths(problems: list[str], name: str) -> None:
    path = ROOT / name
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    for match in PATH_TOKEN.finditer(text):
        token = match.group(1).strip()
        if not starts_with_checked_prefix(token):
            continue
        candidate = token.split("::", 1)[0].strip()
        if any(marker in candidate for marker in ("*", "<", ">", "{", "}", " ")):
            problems.append(f"{name}: не путь в обратных кавычках: {token}")
            continue
        relative = candidate.rstrip("/")
        if not relative or not (ROOT / relative).exists():
            problems.append(f"{name}: путь не найден: {token}")


def main() -> int:
    problems: list[str] = []
    check_required_files(problems)
    check_readme(problems)
    check_architecture(problems)
    check_backup_doc(problems)
    check_links(problems)
    check_paths(problems, "MAP.md")
    check_paths(problems, "STRUCTURE.md")
    if problems:
        print("Проверка документации не пройдена:", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print("Документация согласована")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

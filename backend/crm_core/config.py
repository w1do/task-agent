from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from .modules_registry import BUILTIN_MODULE_NAMES

CORE_VERSION = "0.1.0"
API_VERSION = "1"

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
ENV_FILE = REPO_ROOT / ".env"


def normalize_database_url(url: str) -> str:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    path = url[len(prefix):]
    if not path or path == ":memory:" or path.startswith("/"):
        return url
    return f"{prefix}{(BACKEND_DIR / path).as_posix()}"


class SearchConfigSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    search_config: Literal["russian", "simple"] = Field(
        default="russian",
        validation_alias="CRM_SEARCH_CONFIG",
    )


def resolve_search_config() -> str:
    return SearchConfigSettings().search_config


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = Field(
        default="postgresql+psycopg://crm:crm@localhost:5432/crm",
        validation_alias="DATABASE_URL",
    )
    secret_key: SecretStr = Field(validation_alias="CRM_SECRET_KEY")
    superadmin_email: str = Field(validation_alias="CRM_SUPERADMIN_EMAIL")
    superadmin_password: SecretStr = Field(validation_alias="CRM_SUPERADMIN_PASSWORD")
    mcp_api_key: SecretStr = Field(validation_alias="CRM_MCP_API_KEY")
    auto_mode: bool = Field(default=False, validation_alias="CRM_AUTO_MODE")
    field_modules_dir: Path = Field(
        default=Path("../field_modules"),
        validation_alias="CRM_FIELD_MODULES_DIR",
    )
    token_ttl_seconds: int = Field(default=60 * 15, validation_alias="CRM_TOKEN_TTL_SECONDS")
    refresh_token_ttl_seconds: int = Field(
        default=60 * 60 * 24 * 30,
        ge=60,
        validation_alias="CRM_REFRESH_TOKEN_TTL_SECONDS",
        description="Срок жизни refresh-токена в секундах",
    )
    password_reset_ttl_seconds: int = Field(
        default=60 * 60,
        ge=60,
        validation_alias="CRM_PASSWORD_RESET_TTL_SECONDS",
        description="Срок жизни одноразового токена сброса пароля в секундах",
    )
    password_min_length: int = Field(
        default=8,
        ge=1,
        validation_alias="CRM_PASSWORD_MIN_LENGTH",
        description="Минимальная длина пароля",
    )
    login_max_attempts: int = Field(
        default=5,
        ge=1,
        validation_alias="CRM_LOGIN_MAX_ATTEMPTS",
        description="Число неудачных попыток входа до блокировки",
    )
    login_lockout_seconds: int = Field(
        default=900,
        ge=1,
        validation_alias="CRM_LOGIN_LOCKOUT_SECONDS",
        description="Длительность блокировки входа после превышения попыток",
    )
    field_modules_allowlist: list[str] = Field(
        default_factory=list,
        validation_alias="CRM_FIELD_MODULES_ALLOWLIST",
        description="Разрешённые корневые каталоги модулей полей через запятую",
    )
    enabled_modules: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(BUILTIN_MODULE_NAMES),
        validation_alias="CRM_ENABLED_MODULES",
        description="Включённые модули приложения через запятую",
    )
    cors_origins: list[str] = Field(
        default_factory=list,
        validation_alias="CRM_CORS_ORIGINS",
        description="Разрешённые источники CORS через запятую",
    )
    trusted_proxies: list[str] = Field(
        default_factory=list,
        validation_alias="CRM_TRUSTED_PROXIES",
        description="Доверенные адреса прокси через запятую для X-Forwarded-For",
    )
    hsts_enabled: bool = Field(
        default=False,
        validation_alias="CRM_HSTS_ENABLED",
        description="Отдавать Strict-Transport-Security",
    )
    max_body_bytes: int = Field(
        default=1_048_576,
        ge=1024,
        validation_alias="CRM_MAX_BODY_BYTES",
        description="Максимальный размер тела HTTP-запроса в байтах",
    )
    rate_limit_enabled: bool = Field(
        default=True,
        validation_alias="CRM_RATE_LIMIT_ENABLED",
        description="Применять rate limit",
    )
    rate_limit_window_seconds: int = Field(
        default=60,
        ge=1,
        validation_alias="CRM_RATE_LIMIT_WINDOW_SECONDS",
        description="Окно rate limit в секундах",
    )
    rate_limit_ip_requests: int = Field(
        default=600,
        ge=1,
        validation_alias="CRM_RATE_LIMIT_IP_REQUESTS",
        description="Запросов с одного IP за окно",
    )
    rate_limit_subject_requests: int = Field(
        default=600,
        ge=1,
        validation_alias="CRM_RATE_LIMIT_SUBJECT_REQUESTS",
        description="Запросов по ключу или пользователю за окно",
    )
    rate_limit_login_requests: int = Field(
        default=30,
        ge=1,
        validation_alias="CRM_RATE_LIMIT_LOGIN_REQUESTS",
        description="Запросов входа и сброса пароля с одного IP за окно",
    )
    rate_limit_reset_requests: int = Field(
        default=20,
        ge=1,
        validation_alias="CRM_RATE_LIMIT_RESET_REQUESTS",
        description="Запросов сброса пароля с одного IP за окно",
    )
    log_level: str = Field(default="INFO", validation_alias="CRM_LOG_LEVEL")
    log_json: bool = Field(default=True, validation_alias="CRM_LOG_JSON")
    log_stream: Literal["stdout", "stderr"] = Field(
        default="stdout",
        validation_alias="CRM_LOG_STREAM",
        description="Поток вывода логов ядра: stdout или stderr",
    )
    backup_dir: Path = Field(
        default=Path("../backups"),
        validation_alias="CRM_BACKUP_DIR",
        description="Каталог хранения резервных копий базы",
    )
    backup_keep: int = Field(
        default=7,
        ge=1,
        validation_alias="CRM_BACKUP_KEEP",
        description="Сколько последних резервных копий хранить при ротации",
    )
    backup_encryption_key: SecretStr | None = Field(
        default=None,
        validation_alias="CRM_BACKUP_ENCRYPTION_KEY",
        description="Ключ Fernet для шифрования резервных копий; пусто — без шифрования",
    )
    backup_schedule_cron: str = Field(
        default="0 3 * * *",
        validation_alias="CRM_BACKUP_SCHEDULE_CRON",
        description="Расписание резервного копирования в формате cron (минута час день месяц день недели)",
    )
    backup_scheduler_enabled: bool = Field(
        default=False,
        validation_alias="CRM_BACKUP_SCHEDULER_ENABLED",
        description="Запускать фоновый планировщик резервных копий в lifespan ядра",
    )
    migration_inline_limit: int = Field(
        default=1000,
        ge=0,
        validation_alias="CRM_MIGRATION_INLINE_LIMIT",
        description="Сколько записей коллекции мигрировать синхронно при применении черновика",
    )
    migration_batch_size: int = Field(
        default=200,
        ge=1,
        validation_alias="CRM_MIGRATION_BATCH_SIZE",
        description="Размер пакета фоновой миграции записей",
    )
    migration_worker_enabled: bool = Field(
        default=True,
        validation_alias="CRM_MIGRATION_WORKER_ENABLED",
        description="Запускать обработчик фоновых миграций в lifespan ядра",
    )
    search_config: Literal["russian", "simple"] = Field(
        default="russian",
        validation_alias="CRM_SEARCH_CONFIG",
        description="Конфигурация полнотекстового поиска PostgreSQL",
    )
    bulk_max_records: int = Field(
        default=100,
        ge=1,
        validation_alias=AliasChoices("CRM_BULK_MAX_RECORDS", "CRM_MCP_BULK_LIMIT"),
        description="Максимальное число записей в одной bulk-операции",
    )
    task_queue_worker_enabled: bool = Field(
        default=True,
        validation_alias="CRM_TASK_QUEUE_WORKER_ENABLED",
        description="Запускать обработчик фоновой очереди задач в lifespan ядра",
    )
    task_queue_poll_seconds: float = Field(
        default=1.0,
        ge=0.05,
        validation_alias="CRM_TASK_QUEUE_POLL_SECONDS",
        description="Пауза между опросами очереди задач, секунды",
    )
    task_queue_lock_seconds: int = Field(
        default=300,
        ge=1,
        validation_alias="CRM_TASK_QUEUE_LOCK_SECONDS",
        description="Срок блокировки задачи воркером, секунды",
    )
    task_queue_retry_base_seconds: int = Field(
        default=5,
        ge=0,
        validation_alias="CRM_TASK_QUEUE_RETRY_BASE_SECONDS",
        description="Базовая задержка экспоненциального ретрая очереди, секунды",
    )
    task_queue_max_attempts: int = Field(
        default=3,
        ge=1,
        validation_alias="CRM_TASK_QUEUE_MAX_ATTEMPTS",
        description="Число попыток выполнения задачи очереди по умолчанию",
    )
    attachments_dir: Path = Field(
        default=Path("../attachments"),
        validation_alias="CRM_ATTACHMENTS_DIR",
        description="Каталог локального хранилища вложений",
    )
    attachment_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        ge=1,
        validation_alias="CRM_ATTACHMENT_MAX_BYTES",
        description="Максимальный размер вложения в байтах",
    )
    attachment_link_ttl_seconds: int = Field(
        default=300,
        ge=1,
        validation_alias="CRM_ATTACHMENT_LINK_TTL_SECONDS",
        description="Время жизни подписанной ссылки на скачивание вложения, секунды",
    )
    import_max_bytes: int = Field(
        default=2_000_000,
        ge=1,
        validation_alias="CRM_IMPORT_MAX_BYTES",
        description="Максимальный размер файла импорта в байтах",
    )
    import_max_rows: int = Field(
        default=5000,
        ge=1,
        validation_alias="CRM_IMPORT_MAX_ROWS",
        description="Максимальное число строк импорта",
    )
    import_inline_limit: int = Field(
        default=200,
        ge=1,
        validation_alias="CRM_IMPORT_INLINE_LIMIT",
        description="Число строк импорта, обрабатываемых синхронно",
    )
    export_max_rows: int = Field(
        default=10000,
        ge=1,
        validation_alias="CRM_EXPORT_MAX_ROWS",
        description="Максимальное число строк экспорта",
    )
    webhook_allow_private: bool = Field(
        default=False,
        validation_alias="CRM_WEBHOOK_ALLOW_PRIVATE",
        description="Разрешить вебхуки на приватные и loopback адреса",
    )
    webhook_timeout_seconds: float = Field(
        default=5.0,
        ge=0.1,
        validation_alias="CRM_WEBHOOK_TIMEOUT_SECONDS",
        description="Таймаут доставки вебхука, секунды",
    )
    webhook_max_response_bytes: int = Field(
        default=65536,
        ge=1,
        validation_alias="CRM_WEBHOOK_MAX_RESPONSE_BYTES",
        description="Максимальный размер читаемого ответа вебхука в байтах",
    )
    automation_max_depth: int = Field(
        default=3,
        ge=1,
        validation_alias="CRM_AUTOMATION_MAX_DEPTH",
        description="Максимальная глубина цепочки автоматизаций",
    )
    default_locale: str = Field(
        default="ru",
        validation_alias="CRM_DEFAULT_LOCALE",
        description="Язык сообщений по умолчанию",
    )
    locales: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["ru", "en"],
        validation_alias="CRM_LOCALES",
        description="Поддерживаемые локали через запятую",
    )

    @field_validator(
        "field_modules_allowlist",
        "enabled_modules",
        "cors_origins",
        "trusted_proxies",
        "locales",
        mode="before",
    )
    @classmethod
    def _parse_allowlist(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @property
    def resolved_field_modules_dir(self) -> Path:
        path = self.field_modules_dir
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_backup_dir(self) -> Path:
        path = self.backup_dir
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_attachments_dir(self) -> Path:
        path = self.attachments_dir
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()

    @property
    def resolved_field_modules_allowlist(self) -> list[Path]:
        roots: list[Path] = []
        for raw in self.field_modules_allowlist:
            candidate = Path(raw)
            roots.append(candidate if candidate.is_absolute() else (BACKEND_DIR / candidate).resolve())
        return roots

    @property
    def resolved_field_modules_roots(self) -> list[Path]:
        allowlist = self.resolved_field_modules_allowlist
        return allowlist if allowlist else [self.resolved_field_modules_dir]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

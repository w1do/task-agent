from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from .app_modules import build_builtin_registry
from .config import CORE_VERSION, Settings, get_settings
from .context import AppContext
from .errors import CrmError, error_body
from .http_security import (
    BodyLimitMiddleware,
    RateLimitMiddleware,
    sanitize_header_value,
)
from .logging import configure_logging, current_trace_id
from .modules_registry import ModuleRegistry
from .services import api_keys as api_keys_service
from .services import auth as auth_service
from .services import modules as modules_service

logger = logging.getLogger("crm_core")
request_logger = structlog.get_logger("crm_core.http")

_HTTP_CODES = {
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
}

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
}


def create_app(
    settings: Settings | None = None,
    *,
    module_registry: ModuleRegistry | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings)
    ctx = AppContext.build(resolved_settings)
    registry = module_registry or build_builtin_registry()
    enabled_modules = registry.resolve(resolved_settings.enabled_modules)
    ctx.app_modules = enabled_modules

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            async with ctx.session_factory() as session:
                await auth_service.ensure_superadmin(session, resolved_settings)
                await api_keys_service.ensure_legacy_key(session, resolved_settings)
                await modules_service.load_registry(ctx, session)
                await modules_service.sync_registrations(session, ctx.registry)
            for module in enabled_modules:
                for startup in module.startup_tasks:
                    await startup(ctx)
        except Exception as exc:  # noqa: BLE001 - fail fast with actionable message
            logger.error(
                "Не удалось инициализировать базу данных (%s). Выполните `crm init` или "
                "`alembic upgrade head`.",
                exc,
            )
            raise
        background_tasks: list[asyncio.Task[None]] = []
        for module in enabled_modules:
            for factory in module.background_tasks:
                coroutine = factory(ctx)
                if coroutine is not None:
                    background_tasks.append(asyncio.create_task(coroutine))
        try:
            yield
        finally:
            for task in background_tasks:
                task.cancel()
            for task in background_tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            await ctx.engine.dispose()

    app = FastAPI(title="CRM Core", version=CORE_VERSION, lifespan=lifespan)
    app.state.ctx = ctx
    _register_error_handlers(app)
    app.add_middleware(
        RateLimitMiddleware,
        settings=resolved_settings,
        limiter=ctx.rate_limiter,
    )
    app.add_middleware(BodyLimitMiddleware, settings=resolved_settings)
    allowed_origins = [
        origin.strip()
        for origin in resolved_settings.cors_origins
        if origin.strip() and origin.strip() != "*"
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Trace-ID"],
    )
    _register_request_context(app, resolved_settings)
    for module in enabled_modules:
        for router in module.routers:
            app.include_router(router)
    return app


def _register_request_context(app: FastAPI, resolved_settings: Settings) -> None:
    @app.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        request_id = sanitize_header_value(request.headers.get("X-Request-ID") or "") or uuid4().hex
        trace_id = sanitize_header_value(request.headers.get("X-Trace-ID") or "") or uuid4().hex
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id, trace_id=trace_id)
        started_at = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                request_logger.exception(
                    "unhandled_request_error",
                    method=request.method,
                    path=request.url.path,
                )
                response = JSONResponse(
                    error_body("internal_error", "Внутренняя ошибка", {}, trace_id),
                    status_code=500,
                )
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Trace-ID"] = trace_id
            for header, value in _SECURITY_HEADERS.items():
                response.headers.setdefault(header, value)
            if resolved_settings.hsts_enabled:
                response.headers.setdefault(
                    "Strict-Transport-Security",
                    "max-age=31536000; includeSubDomains",
                )
            request_logger.info(
                "request_completed",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
            return response
        finally:
            structlog.contextvars.clear_contextvars()


async def _localized_message(
    request: Request,
    code: str,
    default_message: str,
) -> str:
    from .i18n import resolve_request_locale, translate
    from .tenancy import DEFAULT_TENANT_ID, set_session_tenant

    ctx = getattr(request.app.state, "ctx", None)
    if ctx is None:
        return default_message
    session = None
    try:
        async with ctx.session_factory() as error_session:
            set_session_tenant(error_session, DEFAULT_TENANT_ID)
            session = error_session
            locale = await resolve_request_locale(request, ctx.settings, session)
    except Exception:
        locale = "ru"
        try:
            locale = await resolve_request_locale(request, ctx.settings, None)
        except Exception:
            locale = ctx.settings.default_locale
    return translate(ctx.settings, code, locale, default_message)


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CrmError)
    async def _crm_error(request: Request, exc: CrmError) -> JSONResponse:
        message = await _localized_message(request, exc.code, exc.message)
        payload = exc.to_payload(current_trace_id())
        payload["error"]["message"] = message
        return JSONResponse(payload, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        message = await _localized_message(request, "VALIDATION_ERROR", "Ошибка валидации запроса")
        return JSONResponse(
            error_body(
                "VALIDATION_ERROR",
                message,
                {"errors": details},
                current_trace_id(),
            ),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "INTERNAL_ERROR" if exc.status_code >= 500 else "HTTP_ERROR")
        message = await _localized_message(request, code, str(exc.detail))
        return JSONResponse(
            error_body(code, message, {}, current_trace_id()),
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def _unhandled_error(_request: Request, exc: Exception) -> JSONResponse:
        request_logger.exception(
            "unhandled_error",
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        return JSONResponse(
            error_body("internal_error", "Внутренняя ошибка", {}, current_trace_id()),
            status_code=500,
        )


app = create_app()

"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import ROUTERS
from .config import CORE_VERSION, Settings, get_settings
from .context import AppContext
from .errors import CrmError
from .services import auth as auth_service
from .services import modules as modules_service

logger = logging.getLogger("crm_core")

_HTTP_CODES = {
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    ctx = AppContext.build(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ctx.registry.load(resolved_settings.resolved_field_modules_dir)
        try:
            with ctx.session_factory() as session:
                auth_service.ensure_superadmin(session, resolved_settings)
                modules_service.sync_registrations(session, ctx.registry)
        except Exception as exc:  # noqa: BLE001 - fail fast with actionable message
            logger.error(
                "Не удалось инициализировать базу данных (%s). Выполните `crm init` или "
                "`alembic upgrade head`.",
                exc,
            )
            raise
        yield
        ctx.engine.dispose()

    app = FastAPI(title="CRM Core", version=CORE_VERSION, lifespan=lifespan)
    app.state.ctx = ctx
    _register_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router)
    return app


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(CrmError)
    async def _crm_error(_request: Request, exc: CrmError) -> JSONResponse:
        return JSONResponse(exc.to_payload(), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Ошибка валидации запроса",
                    "details": {"errors": details},
                },
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "INTERNAL_ERROR" if exc.status_code >= 500 else "HTTP_ERROR")
        return JSONResponse(
            {"error": {"code": code, "message": str(exc.detail), "details": {}}},
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def _unhandled_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Необработанная ошибка", exc_info=exc)
        return JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Внутренняя ошибка",
                    "details": {},
                },
            },
            status_code=500,
        )


app = create_app()

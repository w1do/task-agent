"""Request-scoped dependencies: app context, DB session and the authenticated actor."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import Unauthorized
from ..models import User
from ..security import Principal, decode_access_token

AGENT_KEY_HEADER = "X-CRM-Agent-Key"


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_session(ctx: Annotated[AppContext, Depends(get_ctx)]) -> Iterator[Session]:
    session = ctx.session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_principal(
    request: Request,
    ctx: Annotated[AppContext, Depends(get_ctx)],
    session: Annotated[Session, Depends(get_session)],
) -> Principal:
    agent_key = request.headers.get(AGENT_KEY_HEADER)
    if agent_key is not None:
        expected = ctx.settings.mcp_api_key.get_secret_value()
        try:
            valid = hmac.compare_digest(agent_key, expected)
        except TypeError:
            valid = False
        if not valid:
            raise Unauthorized(
                "Неверный ключ агента",
                details={"header": AGENT_KEY_HEADER},
            )
        return Principal(actor_type="agent", actor_id="agent", is_superadmin=True)

    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthorized(
            "Требуется JWT-токен или ключ агента",
            details={"headers": ["Authorization", AGENT_KEY_HEADER]},
        )
    payload = decode_access_token(ctx.settings, token.strip())
    user_id = payload.get("uid")
    user = session.get(User, user_id) if isinstance(user_id, int) else None
    if user is None or not user.is_active:
        raise Unauthorized("Пользователь не найден или отключён")
    return Principal(
        actor_type="user",
        actor_id=user.email,
        is_superadmin=user.is_superadmin,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
    )


Ctx = Annotated[AppContext, Depends(get_ctx)]
SessionDep = Annotated[Session, Depends(get_session)]
PrincipalDep = Annotated[Principal, Depends(get_principal)]

"""Login and current actor endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from ..errors import Unauthorized
from ..security import create_access_token
from ..services import audit
from ..services import auth as auth_service
from ..services import users as users_service
from .deps import Ctx, PrincipalDep, SessionDep
from .schemas import LoginRequest

router = APIRouter(tags=["auth"])


@router.post("/api/auth/login")
def login(payload: LoginRequest, ctx: Ctx, session: SessionDep) -> dict:
    email = payload.email.strip().lower()
    try:
        user = auth_service.authenticate(session, email, payload.password)
    except Unauthorized as exc:
        audit.record_failure(
            ctx,
            actor=audit.Actor(actor_type="user", actor_id=email),
            operation="auth.login",
            target="auth",
            reason=exc.message,
            details={"code": exc.code},
        )
        raise
    token, ttl = create_access_token(ctx.settings, user_id=user.id, email=user.email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ttl,
        "user": users_service.serialize_user(session, user),
    }


@router.get("/api/auth/me")
def me(principal: PrincipalDep) -> dict:
    return {
        "actor_type": principal.actor_type,
        "actor_id": principal.actor_id,
        "is_superadmin": principal.is_superadmin,
        "user_id": principal.user_id,
        "email": principal.email,
        "display_name": principal.display_name,
    }

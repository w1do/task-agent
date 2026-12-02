"""Login, superadmin bootstrap and user authentication."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import Unauthorized
from ..models import User
from ..security import hash_password, verify_password


def ensure_superadmin(session: Session, settings: Settings) -> tuple[User, bool]:
    """Create the ENV superadmin once; repeated calls are no-ops."""
    email = settings.superadmin_email.strip().lower()
    user = session.scalar(select(User).where(User.email == email))
    if user is not None:
        if not user.is_superadmin:
            user.is_superadmin = True
            session.commit()
        return user, False
    user = User(
        email=email,
        password_hash=hash_password(settings.superadmin_password.get_secret_value()),
        display_name="Супер-администратор",
        is_superadmin=True,
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user, True


def authenticate(session: Session, email: str, password: str) -> User:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise Unauthorized("Неверный email или пароль")
    return user

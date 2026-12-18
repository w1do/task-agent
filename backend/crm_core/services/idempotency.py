from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ..errors import IdempotencyConflict
from ..models import JSONValue, utcnow
from ..tenancy import TenantScoped


class IdempotencyRecord(TenantScoped, Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "scope",
            "idempotency_key",
            name="uq_idempotency_tenant_scope_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(80))
    response: Mapped[dict[str, Any]] = mapped_column(JSONValue, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


def canonical_hash(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def build_idempotency_record(
    *,
    scope: str,
    idempotency_key: str,
    request_hash: str,
    resource_type: str,
    resource_id: str | None,
    response: dict[str, Any],
) -> IdempotencyRecord:
    return IdempotencyRecord(
        scope=scope,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        resource_type=resource_type,
        resource_id=resource_id,
        response=response,
    )


def resolve_existing(
    existing: IdempotencyRecord,
    *,
    scope: str,
    idempotency_key: str,
    request_hash: str,
) -> dict[str, Any]:
    if existing.request_hash == request_hash:
        return existing.response
    raise IdempotencyConflict(
        "Ключ идемпотентности уже использован с другим payload",
        details={"idempotency_key": idempotency_key, "scope": scope},
    )

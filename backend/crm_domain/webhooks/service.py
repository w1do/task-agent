from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from crm_core.context import AppContext
from crm_core.errors import NotFound, ValidationError, WebhookUrlBlocked
from crm_core.models import utcnow
from crm_core.security import Principal
from crm_core.services import audit
from crm_core.tenancy import DEFAULT_TENANT_ID, session_tenant, set_session_tenant
from crm_domain import events
from crm_domain.common import iso, module_enabled, paginate, run_idempotent
from crm_domain.task_queue import service as queue_service
from crm_domain.webhooks.models import OutboxEvent, WebhookDelivery, WebhookSubscription

DELIVERY_JOB_KIND = "crm.webhook.deliver"
DELIVERY_STATUSES = frozenset({"pending", "success", "failed", "dead"})
RETRYABLE_STATUSES = frozenset({"failed", "dead"})
WILDCARD_EVENT = "*"
HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _fernet(settings: Any) -> Fernet:
    secret = settings.secret_key.get_secret_value()
    key = base64.urlsafe_b64encode(hashlib.sha256(f"{secret}:webhook".encode()).digest())
    return Fernet(key)


def encrypt_secret(ctx: AppContext, secret: str) -> str:
    return _fernet(ctx.settings).encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(ctx: AppContext, payload: str) -> str:
    try:
        return _fernet(ctx.settings).decrypt(payload.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValidationError("Не удалось расшифровать секрет вебхука", details={}) from exc


def _ip_blocked(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _resolve_addresses(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise WebhookUrlBlocked(
            "Адрес вебхука не разрешается",
            details={"host": host, "reason": str(exc)},
        ) from exc
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr and isinstance(sockaddr[0], str):
            addresses.append(sockaddr[0])
    return addresses


async def validate_webhook_url(ctx: AppContext, url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise WebhookUrlBlocked(
            "Вебхук допускает только http и https",
            details={"url": cleaned, "scheme": parsed.scheme},
        )
    if not parsed.hostname:
        raise WebhookUrlBlocked("В адресе вебхука нет хоста", details={"url": cleaned})
    if parsed.username is not None or parsed.password is not None:
        raise WebhookUrlBlocked(
            "Учётные данные в адресе вебхука запрещены",
            details={"url": cleaned},
        )
    if ctx.settings.webhook_allow_private:
        return cleaned
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    candidates: list[str]
    try:
        ipaddress.ip_address(host)
    except ValueError:
        candidates = await asyncio.to_thread(_resolve_addresses, host, port)
    else:
        candidates = [host]
    if not candidates:
        raise WebhookUrlBlocked("Адрес вебхука не разрешается", details={"host": host})
    blocked = [candidate for candidate in candidates if _ip_blocked(ipaddress.ip_address(candidate))]
    if blocked:
        raise WebhookUrlBlocked(
            "Адрес вебхука указывает на приватный или служебный диапазон",
            details={"host": host, "addresses": blocked},
        )
    return cleaned


def _serialize_subscription(subscription: WebhookSubscription) -> dict[str, Any]:
    return {
        "id": subscription.id,
        "name": subscription.name,
        "url": subscription.url,
        "events": list(subscription.events or []),
        "enabled": subscription.enabled,
        "description": subscription.description,
        "created_by": subscription.created_by,
        "created_at": iso(subscription.created_at),
        "updated_at": iso(subscription.updated_at),
    }


def serialize_delivery(delivery: WebhookDelivery) -> dict[str, Any]:
    return {
        "id": delivery.id,
        "subscription_id": delivery.subscription_id,
        "event_id": delivery.event_id,
        "url": delivery.url,
        "status": delivery.status,
        "attempts": delivery.attempts,
        "response_status": delivery.response_status,
        "duration_ms": delivery.duration_ms,
        "last_error": delivery.last_error,
        "created_at": iso(delivery.created_at),
        "delivered_at": iso(delivery.delivered_at),
        "updated_at": iso(delivery.updated_at),
    }


def _parse_events(raw: Any) -> list[str]:
    if raw is None:
        raise ValidationError("Укажите события вебхука", details={"field": "events"})
    if isinstance(raw, str):
        candidates = [item.strip() for item in raw.split(",")]
    elif isinstance(raw, list):
        candidates = [str(item).strip() for item in raw]
    else:
        raise ValidationError("События вебхука должны быть списком", details={"field": "events"})
    result: list[str] = []
    for item in candidates:
        if item and item not in result:
            result.append(item)
    if not result:
        raise ValidationError("Укажите события вебхука", details={"field": "events"})
    return result


def _text(value: Any, field: str, *, max_length: int, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ValidationError(f"Поле «{field}» обязательно", details={"field": field})
        return None
    if not isinstance(value, str):
        raise ValidationError(f"Поле «{field}» должно быть строкой", details={"field": field})
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise ValidationError(f"Поле «{field}» обязательно", details={"field": field})
        return None
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Поле «{field}» длиннее {max_length} символов",
            details={"field": field, "max_length": max_length},
        )
    return cleaned


async def _publish_outbox(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal | None,
    name: str,
    payload: dict[str, Any],
) -> int | None:
    if not module_enabled(ctx, "crm_webhooks"):
        return None
    tenant_id = session_tenant(session)
    if tenant_id is None:
        tenant_id = principal.tenant_id if principal is not None else DEFAULT_TENANT_ID
    raw_entity_type = payload.get("entity_type")
    raw_entity_id = payload.get("entity_id")
    event = OutboxEvent(
        tenant_id=tenant_id,
        event_type=name,
        entity_type=raw_entity_type if isinstance(raw_entity_type, str) else None,
        entity_id=(
            raw_entity_id
            if isinstance(raw_entity_id, int) and not isinstance(raw_entity_id, bool)
            else None
        ),
        payload=dict(payload),
    )
    session.add(event)
    await session.flush()
    subscriptions = list(
        (await session.scalars(
            select(WebhookSubscription).where(
                WebhookSubscription.tenant_id == tenant_id,
                WebhookSubscription.enabled.is_(True),
            ),
        )).all(),
    )
    for subscription in subscriptions:
        subscribed = list(subscription.events or [])
        if WILDCARD_EVENT not in subscribed and name not in subscribed:
            continue
        delivery = WebhookDelivery(
            tenant_id=tenant_id,
            subscription_id=subscription.id,
            event_id=event.id,
            url=subscription.url,
            status="pending",
        )
        session.add(delivery)
        await session.flush()
        await queue_service.enqueue(
            session,
            kind=DELIVERY_JOB_KIND,
            payload={"delivery_id": delivery.id, "tenant_id": tenant_id},
            max_attempts=ctx.settings.task_queue_max_attempts,
            tenant_id=tenant_id,
        )
    return event.id


events.register_outbox_publisher(_publish_outbox)


async def create_subscription(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        unknown = sorted(set(payload) - {"name", "url", "events", "secret", "description", "enabled"})
        if unknown:
            raise ValidationError("Неизвестные поля вебхука", details={"fields": unknown})
        name = _text(payload.get("name"), "name", max_length=200, required=True) or ""
        raw_url = _text(payload.get("url"), "url", max_length=2048, required=True) or ""
        url = await validate_webhook_url(ctx, raw_url)
        events_list = _parse_events(payload.get("events"))
        description = _text(payload.get("description"), "description", max_length=2000)
        raw_secret = payload.get("secret")
        secret = _text(raw_secret, "secret", max_length=200) if raw_secret is not None else None
        if secret is None:
            secret = secrets.token_urlsafe(32)
        subscription = WebhookSubscription(
            tenant_id=principal.tenant_id,
            name=name,
            url=url,
            events=events_list,
            secret_encrypted=encrypt_secret(ctx, secret),
            enabled=bool(payload.get("enabled", True)),
            description=description,
            created_by=principal.actor_id,
        )
        session.add(subscription)
        await session.flush()
        response = {**_serialize_subscription(subscription), "secret": secret}
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.webhook.create",
            target=f"crm_webhook:{subscription.id}",
            details={"url": url, "events": events_list},
        )
        return response, str(subscription.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.webhooks.create",
        idempotency_key=idempotency_key,
        payload=payload,
        resource_type="crm_webhook",
        operation="crm.webhook.create",
        target="crm_webhook:new",
        action=action,
    )


async def get_subscription(session: AsyncSession, subscription_id: int) -> WebhookSubscription:
    subscription = await session.get(WebhookSubscription, subscription_id)
    if subscription is None:
        raise NotFound(f"Вебхук {subscription_id} не найден", details={"webhook_id": subscription_id})
    return subscription


async def update_subscription(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    subscription_id: int,
    payload: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        subscription = await get_subscription(session, subscription_id)
        unknown = sorted(set(payload) - {"name", "url", "events", "secret", "description", "enabled"})
        if unknown:
            raise ValidationError("Неизвестные поля вебхука", details={"fields": unknown})
        if "name" in payload:
            subscription.name = _text(payload.get("name"), "name", max_length=200, required=True) or ""
        if "url" in payload:
            subscription.url = await validate_webhook_url(
                ctx,
                _text(payload.get("url"), "url", max_length=2048, required=True) or "",
            )
        if "events" in payload:
            subscription.events = _parse_events(payload.get("events"))
        if "description" in payload:
            subscription.description = _text(payload.get("description"), "description", max_length=2000)
        if "enabled" in payload:
            subscription.enabled = bool(payload.get("enabled"))
        raw_secret = payload.get("secret")
        new_secret: str | None = None
        if raw_secret is not None:
            new_secret = _text(raw_secret, "secret", max_length=200, required=True)
            subscription.secret_encrypted = encrypt_secret(ctx, new_secret or "")
        subscription.updated_at = utcnow()
        await session.flush()
        response = _serialize_subscription(subscription)
        if new_secret is not None:
            response["secret"] = new_secret
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.webhook.update",
            target=f"crm_webhook:{subscription.id}",
            details={"fields": sorted(payload)},
        )
        return response, str(subscription.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.webhooks.update",
        idempotency_key=idempotency_key,
        payload={"webhook_id": subscription_id, "data": payload},
        resource_type="crm_webhook",
        operation="crm.webhook.update",
        target=f"crm_webhook:{subscription_id}",
        action=action,
    )


async def delete_subscription(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    subscription_id: int,
) -> dict[str, Any]:
    subscription = await get_subscription(session, subscription_id)
    await session.delete(subscription)
    await session.flush()
    audit.record(
        session,
        actor=principal.actor,
        operation="crm.webhook.delete",
        target=f"crm_webhook:{subscription_id}",
        details={"url": subscription.url},
    )
    await session.commit()
    return {"deleted": True, "id": subscription_id}


async def list_subscriptions(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(WebhookSubscription)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=WebhookSubscription.id,
        secret="crm-webhooks",
        scope="crm.webhooks.list",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [_serialize_subscription(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def get_subscription_payload(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    subscription_id: int,
) -> dict[str, Any]:
    return _serialize_subscription(await get_subscription(session, subscription_id))


async def list_deliveries(
    session: AsyncSession,
    _ctx: AppContext,
    _principal: Principal,
    *,
    subscription_id: int | None = None,
    event_id: int | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    statement = select(WebhookDelivery)
    if subscription_id is not None:
        statement = statement.where(WebhookDelivery.subscription_id == subscription_id)
    if event_id is not None:
        statement = statement.where(WebhookDelivery.event_id == event_id)
    if status is not None:
        if status not in DELIVERY_STATUSES:
            raise ValidationError(
                "Неизвестный статус доставки",
                details={"status": status, "available": sorted(DELIVERY_STATUSES)},
            )
        statement = statement.where(WebhookDelivery.status == status)
    rows, total, next_cursor = await paginate(
        session,
        statement,
        id_column=WebhookDelivery.id,
        secret="crm-webhook-deliveries",
        scope="crm.webhooks.deliveries",
        cursor=cursor,
        limit=limit,
    )
    return {
        "items": [serialize_delivery(row) for row in rows],
        "total": total,
        "limit": min(limit, 200),
        "next_cursor": next_cursor,
    }


async def get_delivery(session: AsyncSession, delivery_id: int) -> WebhookDelivery:
    delivery = await session.get(WebhookDelivery, delivery_id)
    if delivery is None:
        raise NotFound(
            f"Доставка вебхука {delivery_id} не найдена",
            details={"delivery_id": delivery_id},
        )
    return delivery


async def retry_delivery(
    session: AsyncSession,
    ctx: AppContext,
    principal: Principal,
    delivery_id: int,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    async def action() -> tuple[dict[str, Any], str | None]:
        delivery = await get_delivery(session, delivery_id)
        if delivery.status not in RETRYABLE_STATUSES:
            raise ValidationError(
                "Повторить можно только неудачную доставку",
                details={
                    "delivery_id": delivery_id,
                    "status": delivery.status,
                    "available": sorted(RETRYABLE_STATUSES),
                },
            )
        delivery.status = "pending"
        delivery.last_error = None
        delivery.updated_at = utcnow()
        await queue_service.enqueue(
            session,
            kind=DELIVERY_JOB_KIND,
            payload={"delivery_id": delivery.id, "tenant_id": delivery.tenant_id},
            max_attempts=ctx.settings.task_queue_max_attempts,
            tenant_id=delivery.tenant_id,
        )
        await session.flush()
        response = serialize_delivery(delivery)
        audit.record(
            session,
            actor=principal.actor,
            operation="crm.webhook.delivery.retry",
            target=f"crm_webhook_delivery:{delivery.id}",
            details={"subscription_id": delivery.subscription_id},
        )
        return response, str(delivery.id)

    return await run_idempotent(
        session,
        ctx,
        principal,
        scope="crm.webhooks.delivery.retry",
        idempotency_key=idempotency_key,
        payload={"delivery_id": delivery_id},
        resource_type="crm_webhook_delivery",
        operation="crm.webhook.delivery.retry",
        target=f"crm_webhook_delivery:{delivery_id}",
        action=action,
    )


def sign_payload(secret: str, timestamp: str, body: bytes) -> str:
    message = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def _send_delivery(
    ctx: AppContext,
    *,
    url: str,
    body: bytes,
    headers: dict[str, str],
) -> tuple[int, int]:
    started = time.perf_counter()
    client_options: dict[str, Any] = {"timeout": ctx.settings.webhook_timeout_seconds}
    if HTTP_TRANSPORT is not None:
        client_options["transport"] = HTTP_TRANSPORT
    async with httpx.AsyncClient(**client_options) as client:
        async with client.stream("POST", url, content=body, headers=headers) as response:
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total >= ctx.settings.webhook_max_response_bytes:
                    break
            status_code = response.status_code
    duration_ms = int((time.perf_counter() - started) * 1000)
    return status_code, duration_ms


async def deliver_webhook(ctx: AppContext, payload: dict[str, Any]) -> None:
    raw_id = payload.get("delivery_id")
    if not isinstance(raw_id, int) or isinstance(raw_id, bool):
        raise ValidationError("В payload доставки нет delivery_id", details={"payload": payload})
    async with ctx.session_factory() as session:
        delivery = await session.get(WebhookDelivery, raw_id)
        if delivery is None:
            return
        tenant_id = delivery.tenant_id
        set_session_tenant(session, tenant_id)
        event = await session.get(OutboxEvent, delivery.event_id) if delivery.event_id else None
        subscription = (
            await session.get(WebhookSubscription, delivery.subscription_id)
            if delivery.subscription_id
            else None
        )
        secret = decrypt_secret(ctx, subscription.secret_encrypted) if subscription is not None else ""
        event_type = event.event_type if event is not None else "unknown"
        event_payload = dict(event.payload or {}) if event is not None else {}
        event_id = event.id if event is not None else delivery.event_id
        url = delivery.url
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "X-CRM-Event": event_type,
            "X-CRM-Event-Id": str(event_id or delivery.id),
        }
        if secret:
            timestamp = str(int(time.time()))
            body = json.dumps(
                {
                    "event_id": event_id,
                    "event_type": event_type,
                    "entity_type": event.entity_type if event is not None else None,
                    "entity_id": event.entity_id if event is not None else None,
                    "data": event_payload,
                    "timestamp": int(timestamp),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            headers["X-CRM-Timestamp"] = timestamp
            headers["X-CRM-Signature"] = sign_payload(secret, timestamp, body)
        else:
            body = json.dumps(
                {
                    "event_id": event_id,
                    "event_type": event_type,
                    "entity_type": event.entity_type if event is not None else None,
                    "entity_id": event.entity_id if event is not None else None,
                    "data": event_payload,
                    "timestamp": int(time.time()),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
    if not ctx.settings.webhook_allow_private:
        current = await validate_webhook_url(ctx, url)
        url = current
    error: Exception | None = None
    response_status: int | None = None
    duration_ms: int | None = None
    try:
        response_status, duration_ms = await _send_delivery(
            ctx,
            url=url,
            body=body,
            headers=headers,
        )
        if response_status < 200 or response_status >= 300:
            error = RuntimeError(f"Вебхук ответил HTTP {response_status}")
    except httpx.HTTPError as exc:
        error = exc
    except Exception as exc:
        error = exc
    async with ctx.session_factory() as session:
        set_session_tenant(session, tenant_id)
        delivery = await session.get(WebhookDelivery, raw_id)
        if delivery is None:
            return
        delivery.attempts = delivery.attempts + 1
        delivery.response_status = response_status
        delivery.duration_ms = duration_ms
        delivery.updated_at = utcnow()
        if error is None:
            delivery.status = "success"
            delivery.last_error = None
            delivery.delivered_at = utcnow()
        else:
            delivery.last_error = str(error) or type(error).__name__
            if delivery.attempts >= ctx.settings.task_queue_max_attempts:
                delivery.status = "dead"
            else:
                delivery.status = "failed"
        await session.commit()
    if error is not None:
        raise error

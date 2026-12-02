"""Draft pipeline helpers shared by the mutation tools."""

from __future__ import annotations

from typing import Any

from ..core_client import CoreClient


def compact(**values: Any) -> dict[str, Any]:
    """Drop ``None`` values so absent optional parameters never reach the core."""
    return {key: value for key, value in values.items() if value is not None}


async def describe_draft(
    client: CoreClient,
    draft: dict[str, Any],
    *,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Uniform tool payload: the draft, its preview, whether it was auto-applied and next steps."""
    draft_id = draft.get("id")
    applied = draft.get("status") == "applied"
    payload: dict[str, Any] = {
        "applied": applied,
        "draft": draft,
        "preview": None,
        "result": draft.get("result") if applied else None,
    }
    if applied:
        payload["message"] = "Ядро применило изменение сразу: включён авторежим, изменение аддитивное."
        payload["next_steps"] = ["Проверьте результат через get_collection_schema или get_navigation."]
        return payload

    if preview is None:
        fetched = await client.request("GET", f"/api/drafts/{draft_id}/preview")
        preview = fetched.get("preview") if isinstance(fetched, dict) else None
    payload["preview"] = preview
    classification = (preview or {}).get("classification")

    if draft.get("status") == "invalid" or classification == "invalid":
        payload["message"] = "Черновик содержит ошибки: исправьте операции или raw JSON и повторите превью."
        payload["next_steps"] = [
            f"edit_draft(draft_id={draft_id}, operations=[...]) "
            f"или edit_draft(draft_id={draft_id}, raw='...')",
            f"preview_draft(draft_id={draft_id})",
            f"reject_draft(draft_id={draft_id})",
        ]
        return payload

    if classification == "destructive":
        payload["message"] = (
            "Черновик содержит деструктивные изменения: для применения нужен "
            "apply_draft(confirm_destructive=true)."
        )
        apply_call = f"apply_draft(draft_id={draft_id}, confirm_destructive=true)"
    else:
        payload["message"] = "Черновик подготовлен (аддитивные изменения). Проверьте превью и примените."
        apply_call = f"apply_draft(draft_id={draft_id})"
    payload["next_steps"] = [
        f"preview_draft(draft_id={draft_id})",
        apply_call,
        f"reject_draft(draft_id={draft_id})",
    ]
    return payload


async def create_draft_flow(
    client: CoreClient,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    base_version: int | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Create a draft in the core and describe its outcome for the agent."""
    body = compact(
        operations=operations,
        raw=raw,
        base_version=base_version,
        idempotency_key=idempotency_key,
        note=note,
    )
    draft = await client.request("POST", "/api/drafts", json=body)
    return await describe_draft(client, draft)

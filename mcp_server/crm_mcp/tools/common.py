from __future__ import annotations

from typing import Any

from ..errors import raise_tool_error
from ..service.base import CrmService


def compact(**values: Any) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


async def describe_draft(
    service: CrmService,
    draft: dict[str, Any],
    *,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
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
        if not isinstance(draft_id, int):
            raise_tool_error(
                "VALIDATION_ERROR",
                "У черновика нет идентификатора",
                {"draft": draft},
            )
        fetched = await service.preview_draft(draft_id)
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
    service: CrmService,
    *,
    operations: list[dict[str, Any]] | None = None,
    raw: str | None = None,
    base_version: int | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    draft = await service.create_draft(
        operations=operations,
        raw=raw,
        base_version=base_version,
        idempotency_key=idempotency_key,
        note=note,
    )
    return await describe_draft(service, draft)

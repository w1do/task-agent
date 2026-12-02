"""Deterministic heuristic generation of a collection draft from a text prompt."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..errors import ValidationError
from ..models import Collection
from ..security import Principal
from . import drafts as drafts_service

_TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}

_NAME_RE = re.compile(
    r"(?:коллекци[юяи]|раздел|список|таблиц[ауы]|справочник)\s+[«\"“']?([^»\"”'\n,.;:]{2,60})",
    re.IGNORECASE,
)
_STATUS_OPTIONS_RE = re.compile(r"статус[а-яё]*\s*[:\-–]\s*([^.;\n]+)", re.IGNORECASE)
_PREFIX_NAME_RE = re.compile(r"^\s*([^:;\n]{2,60}?)\s*:\s*\S")
_PREFIX_STOPWORDS = (
    "создай",
    "создать",
    "добавь",
    "добавить",
    "сделай",
    "сделать",
    "нужен",
    "нужна",
    "нужно",
    "хочу",
    "прошу",
    "постро",
    "сформир",
    "сгенер",
    "заведи",
    "завести",
    "новый",
    "новая",
    "новое",
)

DEFAULT_STATUS_OPTIONS = [
    {"value": "new", "label": "Новый", "color": "blue"},
    {"value": "in_progress", "label": "В работе", "color": "amber"},
    {"value": "won", "label": "Успешно", "color": "green"},
    {"value": "lost", "label": "Отказ", "color": "red"},
]

_FIELD_KEYWORDS = (
    "телефон",
    "phone",
    "сумма",
    "стоимость",
    "цена",
    "дата",
    "срок",
    "адрес",
    "комментарий",
    "примечание",
    "фамилия",
    "имя",
    "реквизит",
    "количество",
    "email",
    "почта",
)


def _slugify(value: str, *, sep: str = "-") -> str:
    lowered = value.strip().lower()
    transliterated = "".join(_TRANSLIT.get(char, char) for char in lowered)
    cleaned = re.sub(r"[^a-z0-9]+", sep, transliterated).strip(sep)
    if not cleaned:
        return ""
    if not cleaned[0].isalpha():
        cleaned = f"c{sep}{cleaned}"
    return cleaned


def status_options(prompt: str) -> list[dict[str, Any]]:
    match = _STATUS_OPTIONS_RE.search(prompt)
    if match:
        parts = [
            part.strip(" .")
            for part in re.split(r"[,/|]|\s+и\s+", match.group(1))
            if part.strip(" .")
        ]
        options = []
        for index, part in enumerate(parts[:12]):
            if any(keyword in part.lower() for keyword in _FIELD_KEYWORDS):
                break
            value = _slugify(part, sep="_") or f"option_{index + 1}"
            options.append({"value": value, "label": part[:60]})
        if len(options) >= 2:
            return options
    return [dict(option) for option in DEFAULT_STATUS_OPTIONS]


def _field(
    key: str,
    label: str,
    field_type: str,
    *,
    required: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "type": field_type,
        "required": required,
        "config": config or {},
    }


def detect_fields(prompt: str) -> list[dict[str, Any]]:
    text = prompt.lower()
    fields: list[dict[str, Any]] = []

    def add(field: dict[str, Any]) -> None:
        if all(existing["key"] != field["key"] for existing in fields):
            fields.append(field)

    if any(word in text for word in ("телефон", "phone", "мобильн", "сотов")):
        add(_field("phone", "Телефон", "phone", config={"default_country_code": "7"}))
    if any(word in text for word in ("статус", "status", "этап", "воронк")):
        add(_field("status", "Статус", "status", config={"options": status_options(prompt)}))
    if "фамилия" in text:
        add(_field("last_name", "Фамилия", "last_name"))
    if any(word in text for word in ("имя", "клиент", "контакт")):
        add(_field("first_name", "Имя", "first_name"))
    if any(
        word in text
        for word in ("реквизит", "инн", "кпп", "огрн", "бик", "расчетный счет", "расчётный счет")
    ):
        add(_field("requisites", "Реквизиты", "requisites"))
    if any(word in text for word in ("сумма", "стоимость", "цена", "бюджет", "amount", "price")):
        add(_field("amount", "Сумма", "number"))
    if any(word in text for word in ("количество", "кол-во", "quantity")):
        add(_field("quantity", "Количество", "number", config={"integer": True}))
    if any(word in text for word in ("email", "e-mail", "почта")):
        add(_field("email", "Email", "text"))
    if any(word in text for word in ("адрес", "address")):
        add(_field("address", "Адрес", "text"))
    if any(word in text for word in ("комментарий", "примечание", "описание", "comment", "note")):
        add(_field("comment", "Комментарий", "text", config={"multiline": True}))
    if any(word in text for word in ("дата", "срок", "date")):
        add(_field("date", "Дата", "text"))
    if any(word in text for word in ("название", "наименование", "заголовок", "title", "name")):
        add(_field("title", "Название", "text", required=True))

    if not fields:
        fields = [
            _field("title", "Название", "text", required=True),
            _field("description", "Описание", "text", config={"multiline": True}),
        ]
    return fields


def _prefix_name(prompt: str) -> str | None:
    """Имя из заголовка «Сделки: поля...» — когда в запросе нет слова «коллекция»."""
    match = _PREFIX_NAME_RE.match(prompt)
    if match is None:
        return None
    candidate = " ".join(match.group(1).split()).strip(" -–—")
    if not candidate or len(candidate) > 60 or len(candidate.split()) > 4:
        return None
    lowered = candidate.lower()
    if lowered.startswith(_PREFIX_STOPWORDS):
        return None
    if any(char.isdigit() for char in candidate):
        return None
    if any(keyword in lowered for keyword in _FIELD_KEYWORDS):
        return None
    return candidate[:1].upper() + candidate[1:]


def collection_name(prompt: str) -> str:
    match = _NAME_RE.search(prompt)
    if match:
        candidate = " ".join(match.group(1).split()).strip(" -–—")
        candidate = re.split(
            r"\s+(?:с|со|и|в|во|на|для|по|из|без|под)\s+|\s*[:;,]",
            candidate,
            maxsplit=1,
        )[0].strip(" -–—")
        if candidate:
            return candidate[:1].upper() + candidate[1:]
    prefix = _prefix_name(prompt)
    if prefix:
        return prefix
    return "Новая коллекция"


def _unique_slug(base: str, existing: set[str]) -> str:
    slug = base or "collection"
    if slug not in existing:
        return slug
    index = 2
    while f"{slug}-{index}" in existing:
        index += 1
    return f"{slug}-{index}"


def generate_operations(prompt: str, existing_slugs: set[str]) -> list[dict[str, Any]]:
    name = collection_name(prompt)
    slug = _unique_slug(_slugify(name), existing_slugs)
    return [
        {
            "op": "create_collection",
            "slug": slug,
            "name": name,
            "description": f"Раздел, сгенерированный по запросу: {prompt.strip()[:200]}",
            "view": {"kind": "table"},
            "fields": detect_fields(prompt),
        },
        {
            "op": "upsert_menu_item",
            "label": name,
            "collection": slug,
            "order": 0,
        },
    ]


def generate_draft(
    session: Session,
    ctx: AppContext,
    principal: Principal,
    prompt: str,
    *,
    idempotency_key: str | None = None,
):  # noqa: ANN201 - returns Draft
    if not prompt or not prompt.strip():
        raise ValidationError("Текстовый запрос не может быть пустым", details={"field": "prompt"})
    existing = set(session.scalars(select(Collection.slug)).all())
    operations = generate_operations(prompt, existing)
    return drafts_service.create_draft(
        session,
        ctx,
        principal,
        operations=operations,
        idempotency_key=idempotency_key,
        note="Сгенерировано по текстовому запросу",
    )

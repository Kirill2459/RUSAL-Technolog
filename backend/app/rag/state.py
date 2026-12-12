"""Состояние диалога: накопление требований и определение темы запроса.

Нужно для сценария «уточнение условий» (п. 3.1 ТЗ): пользователь меняет одно
требование, а ассистент учитывает предыдущие, не начиная подбор заново.
Запрос № 4 из контрольного набора — продолжение диалога по запросу № 1.
"""
from __future__ import annotations

import re

from .terminology import (
    CASTING_CODES,
    detect_alloys,
    detect_casting,
    normalize_text,
    parse_strength_requirements,
)

PRODUCT_PATTERNS: list[tuple[str, str]] = [
    ("кронштейн", "кронштейн (литая деталь)"),
    ("слиток", "цилиндрический слиток"),
    ("катанк", "катанка"),
    ("фольг", "фольга"),
    ("протектор", "протектор"),
    ("лигатур", "лигатура"),
    ("профил", "прессованный профиль"),
    ("плит", "плита/сляб"),
    ("чушк", "чушка"),
    ("проволок", "сварочная проволока"),
    ("отливк", "отливка"),
]

PROPERTY_WORDS: list[tuple[str, str]] = [
    ("свариваем", "свариваемость"),
    ("коррози", "стойкость к коррозии"),
    ("прочност", "прочность"),
    ("пластичн", "пластичность"),
    ("твердост", "твёрдость"),
    ("жаропрочн", "жаропрочность"),
    ("электропровод", "электропроводность"),
    ("обрабатываем", "обрабатываемость"),
]

SIZE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(мм|mm)\b", re.IGNORECASE)

DOMAIN_KEYWORDS = (
    "сплав", "алюмин", "лит", "лить", "отлив", "кокиль", "песчан", "прессован",
    "профил", "слиток", "катанк", "фольг", "протектор", "лигатур", "чушк",
    "глост", "гост", "стандарт", "марк", "прочност", "мпа", "текучест",
    "удлинен", "твердост", "термообработ", "закалк", "старен", "свариваем",
    "коррози", "покрыти", "анодир", "дефект", "размер", "допуск", "диаметр",
    "технолог", "шихт", "расплав", "кристаллизац", "гомогенизац", "прессован",
    "механическ", "химическ", "состав", "примес", "плотност", "пористост",
)

MAXFLOW_HINTS = {
    "6060": "maxiflow6060",
    "6063": "maxiflow6063",
    "6360": "maxiflow6360",
}


def dialog_requirements(user_messages: list[str], dialog_hint: str = "") -> dict:
    joined = "\n".join(user_messages)
    normalized = normalize_text(joined)

    product = ""
    for needle, label in PRODUCT_PATTERNS:
        if needle in normalized:
            product = label  # последнее упоминание важнее
    alloys = detect_alloys(joined)
    casting = detect_casting(joined)

    properties: list[str] = []
    for needle, label in PROPERTY_WORDS:
        if needle in normalized and label not in properties:
            properties.append(label)

    sizes = []
    for match in SIZE_RE.finditer(joined):
        value = match.group(1).replace(",", ".")
        sizes.append(f"{value} мм")

    hint = dialog_hint
    if not hint:
        parts = []
        if product:
            parts.append(product)
        if alloys:
            parts.append("марки: " + ", ".join(alloys))
        if casting:
            parts.append("способ литья: " + CASTING_CODES.get(casting, casting))
        hint = "; ".join(parts)

    return {
        "product": product,
        "alloys": alloys,
        "casting": casting,
        "casting_label": CASTING_CODES.get(casting or "", ""),
        "strength": parse_strength_requirements(joined),
        "properties": properties,
        "sizes": sizes,
        "dialog_hint": hint,
        "doc_hints": [MAXFLOW_HINTS[a] for a in alloys if a in MAXFLOW_HINTS],
    }


def retrieval_query(question: str, state: dict) -> str:
    """Запрос к поиску: текущее сообщение + накопленный контекст диалога."""
    parts = [question]
    if state.get("product") and normalize_text(state["product"]) not in normalize_text(question):
        parts.append(state["product"])
    if state.get("alloys"):
        parts.append(" ".join(state["alloys"]))
    if state.get("casting_label"):
        parts.append(state["casting_label"])
    if state.get("properties"):
        parts.append(" ".join(state["properties"]))
    for req in state.get("strength", []):
        parts.append(f"{req['value']} МПа")
    return " ".join(dict.fromkeys(parts))


def is_out_of_scope(question: str, state: dict, short_followup: bool = False) -> bool:
    normalized = normalize_text(question)
    if any(keyword in normalized for keyword in DOMAIN_KEYWORDS):
        return False
    if detect_alloys(question) or detect_casting(question):
        return False
    if short_followup and (state.get("product") or state.get("alloys")):
        # короткое продолжение диалога («а если...») считаем профильным
        return len(normalized.split()) > 12
    return True

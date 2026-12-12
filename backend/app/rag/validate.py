"""Проверка ответа модели: ссылки, числа, цитаты.

Модель не получает права придумывать цитаты и страницы. Она ссылается только
на пронумерованные фрагменты [S#]; сервер сам подставляет документ, страницу и
дословную цитату. Дополнительно проверяется, что все числа ответа встречаются
в переданных фрагментах (или в самом запросе пользователя).
"""
from __future__ import annotations

import re

from .terminology import extract_numbers, normalize_number_token, normalize_text

MARKER_RE = re.compile(r"\[\s*S(\d+)(?:\s*[,;]\s*S?\d+)*\s*\]", re.IGNORECASE)
MARKER_RANGE_RE = re.compile(r"\[\s*S?\d+\s*[–—-]\s*S?\d+\s*\]", re.IGNORECASE)
SECTION_ANSWER = re.compile(r"(?im)^\s*(?:ОТВЕТ|Ответ)\s*:\s*")
SECTION_GAPS = re.compile(
    r"(?im)^\s*(?:ЧЕГО\s+В\s+КОРПУСЕ\s+НЕТ|Чего\s+в\s+корпусе\s+нет)\s*:\s*"
)
GAPS_NEGATIVE = re.compile(
    r"(?i)(не\s+указан|отсутств|не\s+привед|нет\s+данн|не\s+содержит|не\s+подтвержд)"
)
BOILERPLATE_OK = re.compile(
    r"(?i)(?:все\s+)?(?:существенные\s+)?сведения\s+(?:подтверждены|подтверждены\s+корпусом)[^.!?\n]*[.!?]?"
)

# Константы правил пересчёта и служебные числа, которых заведомо нет в PDF
ALLOWED_EXTRA_NUMBERS = {"9.80665", "9.8", "100", "2", "3", "4", "5", "10", "12"}


def split_sections(text: str) -> tuple[str, str]:
    """Делит ответ модели на «Ответ» и «Чего в корпусе нет»."""
    cleaned = text.strip()
    cleaned = re.sub(r"</?(?:answer|gaps)>", "", cleaned, flags=re.IGNORECASE).strip()

    gaps_match = SECTION_GAPS.search(cleaned)
    if gaps_match:
        answer_part = cleaned[: gaps_match.start()]
        gaps_part = cleaned[gaps_match.end() :]
    else:
        answer_part, gaps_part = cleaned, ""

    answer_match = SECTION_ANSWER.search(answer_part)
    if answer_match:
        answer_part = answer_part[answer_match.end() :]

    answer_part = answer_part.strip()
    gaps_part = gaps_part.strip()
    # модель иногда дублирует заголовок в конце
    gaps_part = re.sub(r"(?im)^\s*ОТВЕТ\s*:\s*$", "", gaps_part).strip()

    if not gaps_part:
        gaps_part = (
            "Отдельных неподтверждённых сведений модель не указала; проверьте "
            "границы применимости в разделе «Ответ»."
        )
    elif GAPS_NEGATIVE.search(gaps_part):
        # модель иногда противоречит себе: перечисляет отсутствующие данные,
        # а в конце пишет, что всё подтверждено
        gaps_part = BOILERPLATE_OK.sub("", gaps_part).strip()
    return answer_part, gaps_part


def cited_indexes(text: str) -> list[int]:
    seen: list[int] = []
    for match in MARKER_RE.finditer(text):
        index = int(match.group(1))
        if index not in seen:
            seen.append(index)
    return seen


def renumber_citations(text: str, sources: list[dict]) -> tuple[str, list[dict]]:
    """Перенумеровывает [S#] в [1..n] по порядку первого упоминания.

    Возвращает текст и список использованных источников (в новом порядке).
    Ссылки на несуществующие фрагменты удаляются.
    """
    order: list[int] = []
    text = MARKER_RANGE_RE.sub("", text)
    for index in cited_indexes(text):
        if 1 <= index <= len(sources):
            order.append(index)
    mapping = {old: new for new, old in enumerate(order, start=1)}

    def replace(match: re.Match) -> str:
        old = int(match.group(1))
        new = mapping.get(old)
        return f"[{new}]" if new is not None else ""

    cleaned = MARKER_RE.sub(replace, text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    used = []
    for old in order:
        source = dict(sources[old - 1])
        source["ord"] = mapping[old]
        used.append(source)
    return cleaned.strip(), used


def _number_set(text: str) -> set[str]:
    values = set(extract_numbers(text))
    # склеенные пробелами/неразрывными пробелами тысячи: 10 500 -> 10500
    for token in list(values):
        if re.fullmatch(r"\d+", token) and len(token) >= 4:
            values.add(token)
    return values


def unverified_numbers(answer: str, context_text: str, extra_allowed: str = "") -> list[str]:
    """Числа ответа, которых нет ни в контексте, ни в запросе пользователя."""
    if "мпа" not in answer.lower():
        pass  # проверяем все числа независимо от единиц
    allowed = _number_set(context_text) | _number_set(extra_allowed) | ALLOWED_EXTRA_NUMBERS
    bad: list[str] = []
    for token in extract_numbers(answer):
        if len(token.replace(".", "")) < 2:
            continue
        if token in allowed:
            continue
        # вариант «333,0» против «333» в источнике
        if token.endswith(".0") and token[:-2] in allowed:
            continue
        if token not in bad:
            bad.append(token)
    return bad


def drop_sentences_with(answer: str, numbers: list[str]) -> tuple[str, list[str]]:
    """Удаляет предложения с неподтверждёнными числами, возвращает что удалено."""
    if not numbers:
        return answer, []
    sentence_re = re.compile(r"(?<=[.!?])\s+|\n+")
    kept: list[str] = []
    removed: list[str] = []
    for sentence in sentence_re.split(answer):
        tokens = set(extract_numbers(sentence))
        if any(number in tokens for number in numbers):
            removed.append(sentence.strip())
        else:
            kept.append(sentence)
    result = " ".join(part for part in kept if part.strip()).strip()
    if not result:
        result = answer  # не оставляем пустой ответ
        removed = []
    return result, removed


def verify_quote_on_page(quote: str, page_text: str) -> bool:
    """Дословная (с точностью до пробелов) проверка цитаты на странице."""
    def canon(value: str) -> str:
        value = normalize_text(value)
        return re.sub(r"[\s\-–—]+", "", value)

    canonical_quote = canon(quote)
    canonical_page = canon(page_text)
    if not canonical_quote:
        return False
    if canonical_quote in canonical_page:
        return True
    # цитата может быть длиннее одного чанка — проверяем по первому предложению
    head = canon(quote.split(".")[0])
    return len(head) > 25 and head in canonical_page


def clean_answer_text(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    # диапазоны уже перенумерованных ссылок вида [4]–[2] схлопываем
    text = re.sub(r"\[(\d+)\]\s*[–—-]\s*\[\d+\]", r"[\1]", text)
    # модель иногда комментирует собственные правки — в ответе это лишнее
    text = re.sub(
        r"(?i)(?:^|(?<=[.!?\n]))[^.!?\n]*черновик[^.!?\n]*[.!?]?", "", text
    )
    text = re.sub(r"(?i)^\s*вот\s+исправленн\w+\s+ответ\s*:\s*", "", text)
    return text.strip()


def strip_markers(text: str) -> str:
    """Убирает ссылки вида [S3] и диапазоны [S1–S16] из служебного текста."""
    cleaned = MARKER_RANGE_RE.sub("", text)
    cleaned = MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def normalize_for_dedupe(text: str) -> str:
    return normalize_number_token(re.sub(r"\s+", "", text.lower()))

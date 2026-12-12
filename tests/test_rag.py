from __future__ import annotations

from backend.app.rag.ingest import split_page
from backend.app.rag.validate import (
    drop_sentences_with,
    renumber_citations,
    split_sections,
    strip_markers,
    unverified_numbers,
    verify_quote_on_page,
)


def test_split_page_keeps_size_and_content() -> None:
    text = "\n".join(f"Строка номер {index} с техническим текстом." for index in range(120))
    chunks = split_page(text)
    assert chunks
    assert all(len(chunk) <= 1100 for chunk in chunks)
    assert "Строка номер 0" in chunks[0]


def test_split_sections() -> None:
    raw = (
        "ОТВЕТ:\nПодходит АК8л [S1].\n\n"
        "ЧЕГО В КОРПУСЕ НЕТ:\nНет данных о свариваемости."
    )
    answer, gaps = split_sections(raw)
    assert "АК8л" in answer
    assert "свариваемости" in gaps


def test_contradictory_boilerplate_removed() -> None:
    raw = (
        "ОТВЕТ:\nТекст [S1].\n\n"
        "ЧЕГО В КОРПУСЕ НЕТ:\nДанные о коррозии не указаны. "
        "Все существенные сведения подтверждены корпусом."
    )
    _answer, gaps = split_sections(raw)
    assert "не указаны" in gaps
    assert "Все существенные" not in gaps


def test_renumber_and_drop_unknown_markers() -> None:
    text = "Первое [S3], второе [S1], ошибочное [S9]."
    sources = [
        {"ord": 1, "doc_id": "a", "page": 1, "quote": "q1"},
        {"ord": 2, "doc_id": "b", "page": 2, "quote": "q2"},
        {"ord": 3, "doc_id": "c", "page": 3, "quote": "q3"},
    ]
    cleaned, used = renumber_citations(text, sources)
    assert "[1]" in cleaned and "[2]" in cleaned
    assert "[3]" not in cleaned
    assert [item["doc_id"] for item in used] == ["c", "a"]


def test_renumber_supports_marker_lists() -> None:
    cleaned, used = renumber_citations("Факт [S2, S5].", [
        {"ord": 1, "doc_id": "a", "page": 1, "quote": "q"},
        {"ord": 2, "doc_id": "b", "page": 2, "quote": "q"},
        {"ord": 3, "doc_id": "c", "page": 3, "quote": "q"},
    ])
    assert cleaned == "Факт [1]."
    assert used[0]["doc_id"] == "b"


def test_strip_markers() -> None:
    assert strip_markers("Нет данных [S1–S4], см. [S2].") == "Нет данных , см. ."


def test_unverified_numbers_detects_fabrication() -> None:
    context = "Временное сопротивление 333 МПа (34,0 кгс/мм²)."
    assert unverified_numbers("Прочность 333 МПа.", context) == []
    assert unverified_numbers("Прочность 350 МПа.", context) == ["350"]


def test_unverified_ignores_alloy_digits() -> None:
    context = "Сплав АК8М3ч, режим Т5, 392 МПа."
    assert unverified_numbers("АК8М3ч при Т5 даёт 392 МПа.", context) == []


def test_drop_sentences_with_number() -> None:
    text = "Первое верное [1]. Второе содержит 999 МПа [1]. Третье снова верное."
    cleaned, removed = drop_sentences_with(text, ["999"])
    assert "999" not in cleaned
    assert len(removed) == 1
    assert "Первое" in cleaned


def test_quote_verification() -> None:
    page = "АК9ч (АЛ4) Т1 — — — 175±5 5-17 Тб 535±5 2-6 Вода, 20—100"
    assert verify_quote_on_page("535±5 2-6 Вода", page) is True
    assert verify_quote_on_page("421 МПа при Т5", page) is False

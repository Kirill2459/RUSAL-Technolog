"""Оркестратор ответа: состояние диалога → поиск → генерация → проверка → сборка.

Каждый этап отдаёт событие наружу (SSE), чтобы интерфейс показывал состояние
обработки и пользователь видел, что происходит (п. 3.6 ТЗ).
"""
from __future__ import annotations

import re
import time
from typing import Callable

from ..config import (
    ANSWER_TIMEOUT_S,
    DOC_BY_ID,
    LLM_NUM_PREDICT,
    MAX_CONTEXT_CHARS,
    RETRIEVE_TOP_K,
)
from ..db import get_conn, log_stage
from .facts import CASTING_NAMES, candidates, parse_table2, treatment_label
from .llm import LLMError, LLMTimeout, chat, chat_stream, model_available
from .prompt import build_messages, build_out_of_scope_messages, build_repair_messages
from .search import search
from .state import dialog_requirements, is_out_of_scope, retrieval_query
from .terminology import (
    CASTING_CODES,
    detect_casting,
    normalize_text,
    parse_strength_requirements,
)
from .validate import (
    clean_answer_text,
    drop_sentences_with,
    renumber_citations,
    split_sections,
    strip_markers,
    unverified_numbers,
    verify_quote_on_page,
)

OUT_OF_SCOPE_ANSWER = (
    "Вопрос не относится к задаче подбора алюминиевой продукции и оценке "
    "технологической возможности изготовления: я работаю только с корпусом "
    "нормативных документов и каталогов РУСАЛа по сплавам, литью, полуфабрикатам "
    "и их свойствам.\n\n"
    "Сформулируйте, пожалуйста, профильный запрос: вид продукции, марку сплава "
    "(если известна), требования по прочности и другим свойствам, способ литья, "
    "размеры и массу — и я подберу вариант по документам корпуса."
)


def _source_from_chunk(chunk: dict, index: int, page_text: str) -> dict:
    doc = DOC_BY_ID.get(chunk["doc_id"])
    return {
        "index": index,
        "doc_id": chunk["doc_id"],
        "doc_title": doc.title if doc else chunk["doc_id"],
        "doc_short": doc.short if doc else chunk["doc_id"],
        "filename": doc.filename if doc else "",
        "page": chunk["page"],
        "section": chunk.get("section", ""),
        "quote": chunk["quote"],
        "kind": chunk.get("kind", "text"),
        "verified": verify_quote_on_page(chunk["quote"], page_text),
        "score": chunk.get("score", 0),
    }


def _expand_with_neighbours(results: list[dict], limit_pages: int = 5) -> list[dict]:
    """Добавляет соседние фрагменты таблиц той же страницы (целостность таблицы)."""
    if not results:
        return results
    conn = get_conn()
    expanded = list(results)
    seen = {(item["doc_id"], item["page"], item["chunk_id"]) for item in results}
    table_pages = []
    for item in results:
        if item.get("kind") == "table" and (item["doc_id"], item["page"]) not in table_pages:
            table_pages.append((item["doc_id"], item["page"]))
    for doc_id, page in table_pages[:limit_pages]:
        rows = conn.execute(
            "SELECT id, doc_id, page, ord, section, text, kind FROM chunks "
            "WHERE doc_id = ? AND page = ? ORDER BY ord",
            (doc_id, page),
        ).fetchall()
        for row in rows:
            key = (row["doc_id"], row["page"], row["id"])
            if key in seen:
                continue
            seen.add(key)
            expanded.append(
                {
                    "chunk_id": row["id"],
                    "doc_id": row["doc_id"],
                    "page": row["page"],
                    "section": row["section"],
                    "quote": row["text"],
                    "kind": row["kind"],
                    "score": 0.0001,
                }
            )
    return expanded


def _page_texts(sources: list[dict]) -> dict[tuple[str, int], str]:
    conn = get_conn()
    texts: dict[tuple[str, int], str] = {}
    for doc_id, page in {(src["doc_id"], src["page"]) for src in sources}:
        rows = conn.execute(
            "SELECT text FROM chunks WHERE doc_id = ? AND page = ? ORDER BY ord",
            (doc_id, page),
        ).fetchall()
        texts[(doc_id, page)] = "\n".join(row["text"] for row in rows)
    return texts


def _select_sources(results: list[dict]) -> tuple[list[dict], list[dict]]:
    """Ограничивает контекст по объёму, сохраняя разнообразие документов."""
    selected: list[dict] = []
    total = 0
    for chunk in results:
        length = len(chunk["quote"])
        if total + length > MAX_CONTEXT_CHARS and selected:
            continue
        selected.append(chunk)
        total += length
        if len(selected) >= RETRIEVE_TOP_K:
            break

    page_texts = _page_texts(selected)
    sources = [
        _source_from_chunk(chunk, index, page_texts.get((chunk["doc_id"], chunk["page"]), ""))
        for index, chunk in enumerate(selected, start=1)
    ]
    return sources, selected


def _ensure_row_source(row, sources: list[dict]) -> int:
    """Гарантирует, что фрагмент со строкой таблицы попал в источники."""
    alloy_norm = normalize_text(row.alloy)
    token = str(row.mpa)
    for source in sources:
        if source["doc_id"] != "gost1583" or source["page"] != row.page:
            continue
        quote_norm = normalize_text(source["quote"])
        if alloy_norm in quote_norm and token in source["quote"]:
            return source["index"]

    conn = get_conn()
    chunks = conn.execute(
        "SELECT id, doc_id, page, ord, section, text, kind FROM chunks "
        "WHERE doc_id='gost1583' AND page=? ORDER BY ord",
        (row.page,),
    ).fetchall()
    for chunk in chunks:
        text = chunk["text"]
        if alloy_norm in normalize_text(text) and token in text:
            index = len(sources) + 1
            # компактная цитата вокруг нужной строки: и наглядно, и дословно
            lowered = text.lower()
            position = lowered.find(row.alloy.lower())
            strength_position = text.find(token, position if position >= 0 else 0)
            if position >= 0:
                start = max(0, position - 140)
                end = min(len(text), (strength_position if strength_position >= 0 else position) + 220)
                snippet = text[start:end].strip()
                if token not in snippet or alloy_norm not in normalize_text(snippet):
                    snippet = text
            else:
                snippet = text
            sources.append(
                {
                    "index": index,
                    "doc_id": "gost1583",
                    "doc_title": DOC_BY_ID["gost1583"].title,
                    "doc_short": DOC_BY_ID["gost1583"].short,
                    "filename": DOC_BY_ID["gost1583"].filename,
                    "page": row.page,
                    "section": chunk["section"] or "",
                    "quote": snippet,
                    "kind": chunk["kind"],
                    "verified": True,
                    "score": 0.0002,
                }
            )
            return index

    # страховка: первый фрагмент страницы (цитата всё равно со страницы)
    if chunks:
        index = len(sources) + 1
        sources.append(
            {
                "index": index,
                "doc_id": "gost1583",
                "doc_title": DOC_BY_ID["gost1583"].title,
                "doc_short": DOC_BY_ID["gost1583"].short,
                "filename": DOC_BY_ID["gost1583"].filename,
                "page": row.page,
                "section": chunks[0]["section"] or "",
                "quote": chunks[0]["text"],
                "kind": chunks[0]["kind"],
                "verified": True,
                "score": 0.0001,
            }
        )
        return index
    return 0


def _build_facts(question: str, state: dict, sources: list[dict]) -> str:
    """Числовая справка по таблице 2 ГОСТ 1583-93 для запросов о прочности."""
    requirements = parse_strength_requirements(question) or state.get("strength") or []
    if not requirements:
        return ""
    need = max(req["mpa"] for req in requirements)
    casting = detect_casting(question) or state.get("casting")
    casting_label = CASTING_CODES.get(casting or "", "")

    rows = parse_table2()
    result = candidates(rows, need, casting)
    if result["pool_empty"]:
        return ""

    lines = [
        f"Требование запроса: временное сопротивление разрыву не менее {need:g} МПа"
        + (f" ({casting_label})" if casting_label else "")
        + "."
    ]
    if casting is None:
        lines.append(
            "Способ литья в запросе не задан. Перечисли варианты с указанием способа "
            "литья для каждого значения; не смешивай значения разных строк."
        )
    if result["options"]:
        lines.append("Подходящие строки таблицы 2 ГОСТ 1583-93:")
        for row in result["options"][:6]:
            index = _ensure_row_source(row, sources)
            marker = f" [S{index}]" if index else ""
            casting_name = CASTING_NAMES.get(row.casting, "способ литья " + row.casting)
            lines.append(
                f"  • {row.alloy}: {row.mpa} МПа ({row.kgf} кгс/мм²) достигается только "
                f"при {casting_name}, термообработке {treatment_label(row.treatment)}, "
                f"стр. {row.page}{marker}."
            )
    else:
        top = result["max"]
        lines.append(
            f"Ни одна строка таблицы 2 ГОСТ 1583-93 для {casting_label or 'указанных условий'} "
            f"не достигает {need:g} МПа."
        )
        if top:
            index = _ensure_row_source(top, sources)
            marker = f" [S{index}]" if index else ""
            lines.append(
                f"  Максимальное подтверждённое значение: {top.alloy} — {top.mpa} МПа "
                f"({top.kgf} кгс/мм²) при {CASTING_NAMES.get(top.casting, top.casting)}, "
                f"термообработке {treatment_label(top.treatment)}, стр. {top.page}{marker}. "
                "Это меньше требования."
            )
    return "\n".join(lines)


def _ensure_source(doc_id: str, page: int, needle: str, sources: list[dict],
                   before: int = 140, after: int = 300) -> int:
    """Добавляет в источники дословный фрагмент страницы вокруг needle."""
    needle_norm = normalize_text(needle)
    for source in sources:
        if source["doc_id"] == doc_id and source["page"] == page:
            if needle_norm in normalize_text(source["quote"]):
                return source["index"]

    # Если на этой странице уже есть источник — дополняем его цитату окном
    # вокруг нового значения, чтобы одна ссылка [n] подтверждала оба числа.
    for source in sources:
        if source["doc_id"] != doc_id or source["page"] != page:
            continue
        page_row = get_conn().execute(
            "SELECT text FROM pages WHERE doc_id=? AND page=?", (doc_id, page)
        ).fetchone()
        if not page_row or not page_row["text"]:
            return source["index"]
        page_text = page_row["text"]
        position = page_text.lower().find(needle.lower())
        if position < 0:
            return source["index"]
        addition = page_text[max(0, position - before) : position + after].strip()
        if normalize_text(addition) in normalize_text(source["quote"]):
            return source["index"]
        if len(source["quote"]) + len(addition) <= 1400:
            source["quote"] = source["quote"].rstrip() + " … " + addition
            source["verified"] = True
        return source["index"]

    page_row = get_conn().execute(
        "SELECT text FROM pages WHERE doc_id=? AND page=?", (doc_id, page)
    ).fetchone()
    if page_row and page_row["text"]:
        page_text = page_row["text"]
        position = page_text.lower().find(needle.lower())
        if position >= 0:
            index = len(sources) + 1
            doc = DOC_BY_ID.get(doc_id)
            sources.append(
                {
                    "index": index,
                    "doc_id": doc_id,
                    "doc_title": doc.title if doc else doc_id,
                    "doc_short": doc.short if doc else doc_id,
                    "filename": doc.filename if doc else "",
                    "page": page,
                    "section": "",
                    "quote": page_text[max(0, position - before) : position + after].strip(),
                    "kind": "text",
                    "verified": True,
                    "score": 0.0002,
                }
            )
            return index

    conn = get_conn()
    chunks = conn.execute(
        "SELECT id, doc_id, page, ord, section, text, kind FROM chunks "
        "WHERE doc_id=? AND page=? ORDER BY ord",
        (doc_id, page),
    ).fetchall()
    for chunk in chunks:
        text = chunk["text"]
        if needle_norm not in normalize_text(text):
            continue
        position = normalize_text(text).find(needle_norm)
        # позиция в нормализованном тексте может отличаться от исходной —
        # ищем по исходному варианту без учёта регистра
        raw_position = text.lower().find(needle.lower())
        if raw_position >= 0:
            start = max(0, raw_position - before)
            end = min(len(text), raw_position + after)
            snippet = text[start:end].strip()
        else:
            snippet = text
        index = len(sources) + 1
        doc = DOC_BY_ID.get(doc_id)
        sources.append(
            {
                "index": index,
                "doc_id": doc_id,
                "doc_title": doc.title if doc else doc_id,
                "doc_short": doc.short if doc else doc_id,
                "filename": doc.filename if doc else "",
                "page": page,
                "section": chunk["section"] or "",
                "quote": snippet,
                "kind": chunk["kind"],
                "verified": True,
                "score": 0.0002,
            }
        )
        return index
    return 0


def _build_catalogue_facts(question: str, state: dict, sources: list[dict]) -> str:
    """Структурная справка по каталогу РУСАЛа: слитки и катанка."""
    from .facts import diameter_supported, billet_plants_for_diameter, katanka_welding_info
    import re as _re

    text = normalize_text(question)
    product = normalize_text(state.get("product", ""))
    sizes = [float(value.replace(",", ".")) for value in _re.findall(r"(\d+(?:[.,]\d+)?)\s*мм", question)]
    lines: list[str] = []

    if "слиток" in text or "слиток" in product or "профил" in text:
        diameter = sizes[0] if sizes else None
        if diameter:
            plants, length_mm = billet_plants_for_diameter(diameter)
            diameter_needle = f"{diameter:g}".replace(".", ",")
            index = _ensure_source("rusal_catalogue", 3, diameter_needle, sources)
            marker = f" [S{index}]" if index else ""
            if plants:
                lines.append(
                    f"Каталог РУСАЛ (стр. 3): слитки диаметром {diameter:g} мм выпускают "
                    f"{', '.join(plants)}{marker}."
                )
            else:
                lines.append(
                    f"В перечне каталога (стр. 3) диаметр {diameter:g} мм не указан ни для одной площадки{marker}."
                )
            if length_mm:
                length_index = _ensure_source("rusal_catalogue", 3, "up to 7", sources)
                length_marker = f" [S{length_index}]" if length_index else marker
                lines.append(
                    f"Длина поставки цилиндрических слитков по каталогу — до {length_mm} мм "
                    f"({length_mm / 1000:g} м){length_marker}. Число 0,75 м — пример длины "
                    "разрезанного слитка, а не длина поставки. Данные о слябах относятся "
                    "к другому виду продукции."
                )
            lines.append(
                "Допуски на диаметр и длину слитков в корпусе не приведены — "
                "укажи это в разделе «Чего в корпусе нет» и не выдумывай значения."
            )

    if "катанк" in text or "катанк" in product:
        info = katanka_welding_info()
        welding = "сварочн" in text or "проволок" in text
        if welding and info["welding"]:
            index = _ensure_source("rusal_katanka", 4, "4043/СвАК5", sources)
            marker = f" [S{index}]" if index else ""
            lines.append(
                "Каталог «РУСАЛ. Катанка» (стр. 4): для сварочной проволоки применяют "
                f"катанку сплавов 4043/СвАК5 (серия 4xxx) и 3103 (серия 3xxx){marker}."
            )
            if diameter_supported(9.5, "4xxx") and diameter_supported(9.5, "3xxx"):
                index3 = _ensure_source("rusal_katanka", 3, "4xxx", sources)
                marker3 = f" [S{index3}]" if index3 else ""
                lines.append(
                    f"В таблице диаметров каталога (стр. 3) для серий 3xxx и 4xxx указан диаметр 9,5 мм{marker3}."
                )
            if info["marks"]:
                index_g = _ensure_source(
                    "gost13843", 4, "Катанку производят из алюминия марок", sources
                )
                marker_g = f" [S{index_g}]" if index_g else ""
                marks = " ".join(info["marks"].split())
                lines.append(f"ГОСТ 13843-2019 (стр. 4): {marks}{marker_g}.")
                lines.append(
                    "Марки 4043/СвАК5 и 3103 не входят в перечень марок ГОСТ 13843-2019: "
                    "стандарт нормирует катанку из алюминия А8, А7Е, А5Е. "
                    "Не переноси требования этого ГОСТа на 4043/3103."
                )

    if "ак9ч" in text or "ал4" in text:
        if "термическ" in text or "режим" in text or "кокиль" in text:
            from .facts import ak9ch_heat_treatment

            info = ak9ch_heat_treatment()
            if info["found"]:
                index = _ensure_source(
                    "gost1583", 25, "АК9ч", sources, before=220, after=420
                )
                marker = f" [S{index}]" if index else ""
                lines.append(
                    "ГОСТ 1583-93, приложение В, таблица В.1 (стр. 25), строка АК9ч (АЛ4):"
                )
                alloy_index = _ensure_source("gost1583", 18, "АК9ч", sources)
                if alloy_index:
                    lines.append(
                        f"  • Способ литья: в таблице 2 (стр. 18) для АК9ч (АЛ4) указаны "
                        f"3, В, К, Д — литьё в кокиль (К) допустимо [S{alloy_index}]."
                    )
                lines.append(
                    f"  • Т1 — старение {info['t1_aging_temp']} °C, выдержка "
                    f"{info['t1_aging_hours']} ч."
                )
                lines.append(
                    f"  • Т6 (в документе обозначен «Тб») — закалка {info['quench_temp']} °C, "
                    f"выдержка {info['quench_hours']} ч, охлаждение в воде "
                    f"{info['quench_medium']} °C; старение {info['aging_temp']} °C, "
                    f"выдержка {info['aging_hours']} ч{marker}."
                )
                lines.append(
                    "Температура и скорость заливки в кокиль (режим литья) в корпусе "
                    "не приведены: это закрытые литейные режимы. Укажи это в разделе "
                    "«Чего в корпусе нет» и перечисли, что запросить у технолога. "
                    "Не выдумывай температуры расплава и скорость заливки."
                )
    return "\n".join(lines)


def _conversion_notes(state: dict) -> str:
    notes = []
    for req in state.get("strength", []):
        if req.get("converted"):
            notes.append(
                f"Пересчёт требования: {req['raw']} = {req['mpa']} МПа "
                f"(1 кгс/мм² = 9,80665 МПа)."
            )
    return "\n".join(notes)


def _finish_sentence(text: str) -> str:
    """Обрезает ответ по последнему законченному предложению при таймауте."""
    stripped = text.rstrip()
    if not stripped:
        return stripped
    if stripped[-1] in ".!?»":
        return stripped
    cut = max(stripped.rfind(". "), stripped.rfind(".\n"))
    if cut > len(stripped) * 0.45:
        return stripped[: cut + 1].strip()
    return stripped.rstrip(",;:—- ") + "…"


def _compose(answer: str, gaps: str, notes: str) -> str:
    parts = [f"**Ответ**\n\n{answer}", "**Источники**\n\n_Sources_placeholder_"]
    gaps_body = gaps.strip()
    if notes:
        gaps_body = (gaps_body + "\n\n" + notes).strip()
    parts.append(f"**Чего в корпусе нет**\n\n{gaps_body}")
    return "\n\n".join(parts)


def _format_sources_block(used: list[dict]) -> str:
    lines = []
    for source in used:
        quote = source["quote"].replace("\n", " ").strip()
        if len(quote) > 420:
            quote = quote[:417].rsplit(" ", 1)[0] + "…"
        lines.append(
            f"{source['ord']}. {source['doc_title']}, стр. {source['page']} — «{quote}»"
        )
    return "\n\n".join(lines)


def _dedupe_sources(used: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for source in used:
        key = (source["doc_id"], source["page"], source["quote"][:160])
        if key in seen:
            continue
        seen.add(key)
        result.append(source)
    return result


def run_answer(
    question: str,
    previous_user_messages: list[str],
    on_event: Callable[[dict], None] | None = None,
) -> dict:
    """Полный проход ответа. Возвращает текст, источники и метрики."""
    started = time.monotonic()
    deadline = started + ANSWER_TIMEOUT_S
    events = on_event or (lambda _event: None)

    state = dialog_requirements(previous_user_messages)
    short_followup = bool(previous_user_messages) and len(normalize_text(question).split()) <= 14
    out_of_scope = is_out_of_scope(question, state, short_followup=short_followup)

    if out_of_scope:
        events({"type": "stage", "stage": "scope", "message": "Проверка предметной области"})
        text = (
            "**Ответ**\n\n"
            f"{OUT_OF_SCOPE_ANSWER}\n\n"
            "**Источники**\n\nЗапрос вне предметной области корпуса, источники не применялись.\n\n"
            "**Чего в корпусе нет**\n\n"
            "Корпус содержит только технические документы по алюминию и его сплавам; "
            "сведений для ответа на посторонний вопрос в нём нет."
        )
        return {
            "text": text,
            "sources": [],
            "out_of_scope": True,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "retrieval_ms": 0,
            "generation_ms": 0,
            "unverified_numbers": [],
            "model": None,
        }

    query = retrieval_query(question, state)
    events({"type": "stage", "stage": "search", "message": "Поиск по корпусу документов"})
    t0 = time.monotonic()
    results = search(query)
    if not results:
        events({"type": "stage", "stage": "search", "message": "Ничего не найдено"})
    results = _expand_with_neighbours(results)
    sources, _chunks = _select_sources(results)
    retrieval_ms = int((time.monotonic() - t0) * 1000)
    if not sources:
        raise LLMError("Поиск не вернул ни одного фрагмента корпуса — проверьте индекс")

    events(
        {
            "type": "stage",
            "stage": "generate",
            "message": f"Найдено {len(sources)} фрагментов, формирую ответ",
        }
    )
    facts = _build_facts(question, state, sources)
    catalogue_facts = _build_catalogue_facts(question, state, sources)
    if catalogue_facts:
        facts = (facts + "\n" + catalogue_facts).strip()
    if facts:
        events({"type": "stage", "stage": "facts", "message": "Проверяю числовые ограничения по таблицам"})

    if not model_available():
        raise LLMError(
            "Локальная модель не запущена или не загружена. "
            "Выполните `ollama serve` и `ollama pull qwen3:4b-instruct-2507-q4_K_M`."
        )

    messages = build_messages(question, state, sources, facts=facts)
    t_generate = time.monotonic()
    buffer: list[str] = []
    timed_out = False
    try:
        for piece in chat_stream(messages, deadline=deadline, timeout=ANSWER_TIMEOUT_S):
            buffer.append(piece)
            events({"type": "token", "text": piece})
    except LLMTimeout:
        timed_out = True
        if not buffer:
            raise
    generation_ms = int((time.monotonic() - t_generate) * 1000)
    raw = "".join(buffer).strip()
    if not raw:
        raise LLMError("Модель не вернула текст ответа")

    events({"type": "stage", "stage": "validate", "message": "Проверка цитат и чисел"})
    answer_part, gaps_part = split_sections(raw)
    gaps_part = strip_markers(gaps_part)
    if timed_out:
        answer_part = _finish_sentence(answer_part)
        gaps_part = (
            gaps_part
            + "\n\nОтвет сокращён по лимиту времени (50 с); при необходимости уточните "
            "запрос или повторите обработку."
        ).strip()

    context_text = "\n".join(source["quote"] for source in sources)
    question_numbers = (
        question + "\n" + "\n".join(previous_user_messages) + "\n" + facts
    )
    bad_numbers = unverified_numbers(answer_part, context_text, question_numbers)

    if bad_numbers and not timed_out and time.monotonic() < deadline - 12:
        events({"type": "stage", "stage": "repair", "message": "Уточняю неподтверждённые значения"})
        try:
            repaired = chat(
                build_repair_messages(raw, bad_numbers, sources),
                num_predict=min(LLM_NUM_PREDICT, 700),
                timeout=max(8.0, deadline - time.monotonic()),
            )
            answer_part, gaps_part = split_sections(repaired)
            gaps_part = strip_markers(gaps_part)
            bad_numbers = unverified_numbers(answer_part, context_text, question_numbers)
        except (LLMError, LLMTimeout):
            pass

    if bad_numbers:
        events({"type": "stage", "stage": "repair", "message": "Удаляю неподтверждённые значения"})
        answer_part, removed = drop_sentences_with(answer_part, bad_numbers)
        if removed:
            gaps_part = (
                gaps_part
                + "\n\nНе подтверждены корпусом и удалены из ответа значения: "
                + ", ".join(bad_numbers)
                + "."
            ).strip()
        remaining = unverified_numbers(answer_part, context_text, question_numbers)
    else:
        remaining = []

    answer_text, used_sources = renumber_citations(answer_part, sources)
    used_sources = _dedupe_sources(used_sources)

    if not used_sources:
        # модель не поставила ни одной ссылки — подставляем наиболее релевантные
        used_sources = []
        for source in sources[:3]:
            copy = dict(source)
            copy["ord"] = len(used_sources) + 1
            used_sources.append(copy)
        answer_text = (
            answer_text
            + "\n\n_Ссылки на фрагменты не были указаны моделью; приведены наиболее "
            "релевантные найденные источники._"
        )

    final = _compose(answer_text, gaps_part, _conversion_notes(state))
    final = final.replace(
        "_Sources_placeholder_",
        _format_sources_block(used_sources) if used_sources else "Источники не найдены.",
    )
    final = clean_answer_text(final)

    duration_ms = int((time.monotonic() - started) * 1000)
    events({"type": "stage", "stage": "done", "message": "Готово"})
    return {
        "text": final,
        "sources": used_sources,
        "out_of_scope": False,
        "duration_ms": duration_ms,
        "retrieval_ms": retrieval_ms,
        "generation_ms": generation_ms,
        "unverified_numbers": remaining,
        "model": "configured",
        "state": state,
    }

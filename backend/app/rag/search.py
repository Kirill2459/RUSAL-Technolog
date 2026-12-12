"""Гибридный поиск по корпусу: FTS5 (BM25) + плотные эмбеддинги bge-m3, слияние RRF.

Никаких внешних источников: поиск идёт только по таблице chunks, построенной
из 14 выданных PDF.
"""
from __future__ import annotations

import math
import re
import threading
import time
from array import array

from ..config import (
    DOC_BY_ID,
    EMBED_MODEL,
    OLLAMA_BASE_URL,
    RETRIEVE_CANDIDATES,
    RETRIEVE_TOP_K,
)
from ..db import get_conn
from .ingest import embed_texts, unpack_vector
from .terminology import (
    CAST_ALLOY_ALIASES,
    detect_alloys,
    detect_casting,
    expand_query,
    normalize_text,
    route_documents,
)

_cache_lock = threading.Lock()
_cache: dict[str, object] = {"signature": None, "rows": [], "vectors": {}, "loaded_at": 0.0}

_FTS_SPECIAL = re.compile(r'["*():^-]')

# Служебные и слишком частые слова: в OR-запросе они дают шум (МПа встречается
# на каждой странице) и мешают BM25 найти действительно релевантный фрагмент.
_STOPWORDS = {
    "мпа", "кгс", "мм", "см", "кг", "гост", "стандарт", "стандарта", "таблица",
    "таблице", "сплав", "сплава", "сплавы", "сплавов", "алюминий", "алюминиевый",
    "алюминиевые", "алюминиевых", "для", "или", "при", "как", "что", "это",
    "если", "есть", "нет", "не", "менее", "более", "важна", "важно", "нужен",
    "нужна", "нужно", "какие", "какой", "какая", "который", "которая", "также",
    "может", "можно", "должен", "должны", "быть", "все", "всё", "его", "она",
    "они", "чем", "того", "этом", "этой", "по", "из", "на", "в", "с", "и", "к",
    "о", "у", "за", "от", "до", "по", "же", "ли", "бы", "то",
}


def _safe_fts_query(query: str) -> str:
    """Собирает MATCH-выражение из отдельных значимых слов.

    BM25 сам повышает вес редких слов (ак9ч, кокиль), а служебные и единичные
    частотные слова (мпа, мм, сплав) отбрасываются, иначе они «забивают» выдачу.
    """
    words: list[str] = []
    for raw in re.split(r"\s+OR\s+", query, flags=re.IGNORECASE):
        term = _FTS_SPECIAL.sub(" ", raw).strip().strip('"')
        for word in term.split():
            word = word.strip(".,;:!?()«»\"'")
            if len(word) < 3 or word in _STOPWORDS:
                continue
            if word.isdigit() and len(word) < 4:
                continue
            if word not in words:
                words.append(word)
    # сначала более специфичные (длинные) слова
    words = sorted(words, key=len, reverse=True)[:24]
    return " OR ".join(f'"{word}"' for word in words)


def _load_index() -> tuple[list[dict], dict[int, array]]:
    conn = get_conn()
    signature = conn.execute(
        "SELECT COUNT(*) AS n, MAX(id) AS max_id FROM chunks"
    ).fetchone()
    sig = (signature["n"], signature["max_id"])
    with _cache_lock:
        if _cache["signature"] == sig and _cache["rows"]:
            return _cache["rows"], _cache["vectors"]  # type: ignore[return-value]

    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT c.id, c.doc_id, c.page, c.ord, c.section, c.text, c.kind, c.embedding "
            "FROM chunks c ORDER BY c.id"
        )
    ]
    vectors: dict[int, array] = {}
    for row in rows:
        blob = row.pop("embedding", None)
        if blob:
            vectors[row["id"]] = unpack_vector(blob)
    with _cache_lock:
        _cache.update({"signature": sig, "rows": rows, "vectors": vectors,
                       "loaded_at": time.time()})
    return rows, vectors


def invalidate_cache() -> None:
    with _cache_lock:
        _cache.update({"signature": None, "rows": [], "vectors": {}, "loaded_at": 0.0})


def _cosine(a: array, b: array) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / math.sqrt(na * nb)


def _fts_terms(match_query: str) -> list[str]:
    return [part.strip('"') for part in match_query.split(" OR ") if part.strip('"')]


_df_cache: dict[str, int] = {}


def _document_frequency(term: str) -> int:
    if term in _df_cache:
        return _df_cache[term]
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM chunks_fts WHERE chunks_fts MATCH ?", (f'"{term}"',)
        ).fetchone()
        value = int(row["n"] or 0)
    except Exception:
        value = 0
    _df_cache[term] = value
    return value


def _fts_search(match_query: str, limit: int = 80,
                doc_ids: list[str] | None = None) -> dict[int, float]:
    """BM25-поиск. Каждое значимое слово запрашивается отдельно, результаты
    сливаются по рангам с весом по редкости (IDF): редкие термины (ак9ч,
    кокиль) не тонут в общих словах (литьё, режим)."""
    conn = get_conn()
    terms = _fts_terms(match_query)
    if not terms:
        return {}
    total = max(1, len(_load_index()[0]))
    fused: dict[int, float] = {}
    for term in terms:
        df = _document_frequency(term)
        if df == 0:
            continue
        rarity = 1.0 + 1.8 * math.log((total + 1) / (df + 1))
        try:
            if doc_ids:
                placeholders = ",".join("?" for _ in doc_ids)
                rows = conn.execute(
                    "SELECT f.rowid AS id FROM chunks_fts f JOIN chunks c ON c.id = f.rowid "
                    f"WHERE chunks_fts MATCH ? AND c.doc_id IN ({placeholders}) "
                    "ORDER BY bm25(chunks_fts, 1.0, 0.35) LIMIT ?",
                    (f'"{term}"', *doc_ids, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT rowid AS id FROM chunks_fts WHERE chunks_fts MATCH ? "
                    "ORDER BY bm25(chunks_fts, 1.0, 0.35) LIMIT ?",
                    (f'"{term}"', limit),
                ).fetchall()
        except Exception:
            continue
        for rank, row in enumerate(rows, start=1):
            fused[row["id"]] = fused.get(row["id"], 0.0) + rarity / (20 + rank)
    return fused


def _dense_search(query: str, rows: list[dict], vectors: dict[int, array], limit: int,
                  doc_ids: list[str] | None = None) -> dict[int, float]:
    if not vectors:
        return {}
    try:
        embedded = embed_texts([query], batch_size=1)
    except Exception:
        embedded = [None]
    if not embedded or embedded[0] is None:
        return {}
    allowed = set(doc_ids or [])
    query_vector = array("f", embedded[0])
    scores: list[tuple[float, int]] = []
    for row in rows:
        if allowed and row["doc_id"] not in allowed:
            continue
        vector = vectors.get(row["id"])
        if vector is None:
            continue
        scores.append((_cosine(query_vector, vector), row["id"]))
    scores.sort(reverse=True)
    selected = scores[:limit]
    if not selected:
        return {}
    best = selected[0][0] or 1.0
    return {chunk_id: score / best for score, chunk_id in selected}


def _entity_search(alloys: list[str], doc_ids: list[str] | None = None,
                   limit: int = 40) -> dict[int, float]:
    """Прямой поиск фрагментов, где названа марка сплава (и её эквиваленты).

    Нужен как отдельный канал: страница с таблицей режимов для АК9ч может
    проигрывать по BM25 страницам, где слово «литьё» встречается чаще.
    """
    if not alloys:
        return {}
    conn = get_conn()
    needles: list[str] = []
    for alloy in alloys:
        needles.append(alloy.lower())
        for alias, canonical in CAST_ALLOY_ALIASES.items():
            if canonical == alloy:
                needles.append(alias.lower())
    needles = list(dict.fromkeys(needles))
    if not needles:
        return {}
    where_needle = " OR ".join("lower(c.text) LIKE ?" for _ in needles)
    params: list[object] = [f"%{needle}%" for needle in needles]
    where_doc = ""
    if doc_ids:
        placeholders = ",".join("?" for _ in doc_ids)
        where_doc = f" AND c.doc_id IN ({placeholders})"
        params.extend(doc_ids)
    rows = conn.execute(
        f"SELECT c.id FROM chunks c WHERE ({where_needle}){where_doc} LIMIT ?",
        (*params, limit),
    ).fetchall()
    return {row["id"]: 1.0 for row in rows}


def _heuristic_boost(row: dict, query_norm: str, alloys: list[str], casting: str | None,
                     doc_routes: dict[str, float] | None = None) -> float:
    boost = 1.0
    text_norm = normalize_text(row["text"])
    doc = DOC_BY_ID.get(row["doc_id"])
    if doc is None:
        return boost

    # Маршрутизация по типу запроса: сильный сигнал в пользу профильного документа
    if doc_routes:
        boost += doc_routes.get(row["doc_id"], 0.0)

    # Каталог изготовителя первичен при подборе продукции (правила корпуса)
    if doc.kind in ("catalog", "specification"):
        boost += 0.22
    if row["kind"] == "table":
        boost += 0.12

    alloy_hit = False
    for alloy in alloys:
        needle = normalize_text(alloy)
        if needle and needle in text_norm:
            alloy_hit = True
        for alias, canonical in CAST_ALLOY_ALIASES.items():
            if canonical == alloy and alias in text_norm:
                alloy_hit = True
    if alloy_hit:
        boost *= 3.0
        # марка + характеристики в одном фрагменте — самое ценное доказательство
        if any(
            keyword in text_norm
            for keyword in ("термическ", "режим", "таблиц", "мпа", "закалк",
                            "старен", "кокиль", "песчан", "предел")
        ):
            boost *= 1.6

    if casting:
        code_hint = normalize_text(casting)
        if code_hint == "3" and ("песчан" in text_norm or "землян" in text_norm):
            boost *= 1.3
        if code_hint == "К" and "кокиль" in text_norm:
            boost *= 1.3
        if code_hint == "Д" and "давлен" in text_norm:
            boost *= 1.3

    if "слиток" in query_norm or "цилиндрическ" in query_norm:
        lowered = row["text"].lower()
        if "rolling" in lowered or "slabs" in lowered:
            boost *= 0.45

    for keyword in ("допуск", "предельное отклонение", "длина", "диаметр", "площадк"):
        if keyword in query_norm and keyword in text_norm:
            boost += 0.10
    return boost


def search(query: str, top_k: int = RETRIEVE_TOP_K, candidates: int = RETRIEVE_CANDIDATES) -> list[dict]:
    """Возвращает ранжированные фрагменты корпуса с точным текстом и страницей."""
    rows, vectors = _load_index()
    if not rows:
        return []

    query_norm = normalize_text(query)
    alloys = detect_alloys(query)
    casting = detect_casting(query)
    doc_routes = route_documents(query)
    # если названа конкретная марка MaxiFlow — не тянем спецификации соседних марок
    maxiflow_docs = {"6060": "maxiflow6060", "6063": "maxiflow6063", "6360": "maxiflow6360"}
    specific_maxiflow = {maxiflow_docs[a] for a in alloys if a in maxiflow_docs}
    if specific_maxiflow:
        doc_routes = {
            doc_id: weight
            for doc_id, weight in doc_routes.items()
            if not doc_id.startswith("maxiflow") or doc_id in specific_maxiflow
        }

    fts_scores = _fts_search(_safe_fts_query(expand_query(query)), limit=candidates)
    dense_scores = _dense_search(query, rows, vectors, limit=candidates)

    routed_ids = list(doc_routes.keys())
    routed_scores: dict[int, float] = {}
    if routed_ids:
        routed_fts = _fts_search(
            _safe_fts_query(expand_query(query)), limit=candidates, doc_ids=routed_ids
        )
        routed_dense = _dense_search(
            query, rows, vectors, limit=candidates, doc_ids=routed_ids
        )
        for scores in (routed_fts, routed_dense):
            ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
            for rank, (chunk_id, score) in enumerate(ranked, start=1):
                routed_scores[chunk_id] = max(routed_scores.get(chunk_id, 0.0), score)

    entity_scores = _entity_search(alloys, doc_ids=routed_ids or None)

    by_id = {row["id"]: row for row in rows}
    fused: dict[int, float] = {}
    # Reciprocal Rank Fusion
    for scores, weight in (
        (fts_scores, 1.0),
        (dense_scores, 1.0),
        (routed_scores, 1.8),
        (entity_scores, 2.6),
    ):
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        for rank, (chunk_id, _score) in enumerate(ranked, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (40 + rank)

    if not fused:
        # страховка: хотя бы лексическое совпадение по словам запроса
        words = [w for w in re.findall(r"[а-яa-z0-9]{4,}", query_norm)][:6]
        for row in rows:
            text_norm = normalize_text(row["text"])
            hits = sum(1 for word in words if word in text_norm)
            if hits:
                fused[row["id"]] = hits * 0.2

    ranked_ids = sorted(fused.items(), key=lambda item: item[1], reverse=True)
    results: list[dict] = []
    seen: set[tuple[str, int]] = set()
    for chunk_id, base_score in ranked_ids[: candidates * 2]:
        row = by_id.get(chunk_id)
        if row is None:
            continue
        score = base_score * _heuristic_boost(row, query_norm, alloys, casting, doc_routes)
        key = (row["doc_id"], row["page"])
        # не переполняем выдачу одной страницей: 2 фрагмента на страницу максимум
        page_count = sum(1 for item in results if (item["doc_id"], item["page"]) == key)
        if page_count >= 2:
            continue
        # и не более 3 фрагментов одного документа — нужен обзор корпуса,
        # а не монолог одного PDF
        doc_count = sum(1 for item in results if item["doc_id"] == row["doc_id"])
        doc_cap = 8 if doc_routes.get(row["doc_id"]) else 3
        if doc_count >= doc_cap:
            continue
        doc = DOC_BY_ID.get(row["doc_id"])
        results.append(
            {
                "chunk_id": row["id"],
                "doc_id": row["doc_id"],
                "doc_title": doc.title if doc else row["doc_id"],
                "doc_short": doc.short if doc else row["doc_id"],
                "kind": row["kind"],
                "page": row["page"],
                "section": row["section"],
                "quote": row["text"],
                "score": round(score, 5),
            }
        )
        if len(results) >= top_k:
            break
    results.sort(key=lambda item: item["score"], reverse=True)
    return results


def index_health() -> dict:
    """Проверка готовности поиска для /api/health и понятной ошибки в UI."""
    try:
        rows, vectors = _load_index()
    except Exception as exc:  # pragma: no cover - защита от битой БД
        return {"ready": False, "reason": str(exc)}
    return {
        "ready": bool(rows),
        "chunks": len(rows),
        "with_embeddings": len(vectors),
        "mode": "hybrid" if vectors else "fts-only",
        "embed_model": EMBED_MODEL,
        "ollama": OLLAMA_BASE_URL,
    }

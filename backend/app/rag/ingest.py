"""Индексация корпуса: извлечение текста и таблиц из PDF, чанкинг, FTS5, эмбеддинги.

Правила:
  * чанк никогда не пересекает границу страницы — номер страницы в цитате
    обязан указывать на исходный PDF, а не на внутреннюю разбивку индекса;
  * цитата хранится дословно (нормализуются только пробелы), чтобы её можно
    было найти на странице поиском;
  * таблицы индексируются отдельно, с заголовком и повтором шапки.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from array import array
from pathlib import Path
from typing import Iterable

import pymupdf

from ..config import (
    CHAT_MODEL,
    CORPUS_DIR,
    CORPUS_DOCUMENTS,
    EMBED_MODEL,
    INDEX_DIR,
    OLLAMA_BASE_URL,
    OCR_ENABLED,
    TESSERACT_CMD,
)
from ..db import get_conn, init_db, now_iso, set_meta, tx
from .terminology import build_aliases

CHUNK_SIZE = 900
CHUNK_OVERLAP = 140
TABLE_GROUP_ROWS = 8

_WS = re.compile(r"[ \t\u00a0]+")
_MULTI_NL = re.compile(r"\n{2,}")


def normalize_ws(text: str) -> str:
    text = text.replace("\u00ad", "")
    text = _WS.sub(" ", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return _MULTI_NL.sub("\n", text).strip()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------
# OCR (только для страниц без текстового слоя)
# --------------------------------------------------------------------------
def _tesseract_available() -> bool:
    if not OCR_ENABLED:
        return False
    if Path(TESSERACT_CMD).exists():
        return True
    return shutil.which("tesseract") is not None


def ocr_page(page: "pymupdf.Page") -> str:
    """OCR страницы через CLI tesseract. Возвращает '' при недоступности."""
    if not _tesseract_available():
        return ""
    cmd = TESSERACT_CMD if Path(TESSERACT_CMD).exists() else "tesseract"
    try:
        pix = page.get_pixmap(dpi=220, colorspace=pymupdf.csGRAY)
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "page.png"
            pix.save(str(png))
            out = subprocess.run(
                [cmd, str(png), "stdout", "-l", "rus+eng", "--psm", "6"],
                capture_output=True,
                timeout=120,
            )
            return out.stdout.decode("utf-8", errors="ignore")
    except Exception:
        return ""


# --------------------------------------------------------------------------
# Извлечение страницы
# --------------------------------------------------------------------------
def _table_to_rows(table: "pymupdf.Table") -> list[list[str]]:
    rows: list[list[str]] = []
    try:
        raw = table.extract()
    except Exception:
        return rows
    for row in raw:
        cells = [normalize_ws(str(cell or "")).replace("\n", " ") for cell in row]
        if any(cells):
            rows.append(cells)
    return rows


def _render_table(rows: list[list[str]], caption: str) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [r + [""] * (width - len(r)) for r in rows]
    header, body = norm[0], norm[1:]
    lines = []
    if caption:
        lines.append(caption)
    chunks = []
    if len(body) <= TABLE_GROUP_ROWS:
        groups = [body]
    else:
        groups = [
            body[i : i + TABLE_GROUP_ROWS]
            for i in range(0, len(body), TABLE_GROUP_ROWS)
        ]
    for group in groups:
        parts = [" | ".join(header)]
        parts.extend(" | ".join(row) for row in group)
        chunks.append("\n".join(p for p in parts if p.strip(" |")))
    return "\n\n".join(chunks)


def _page_caption(text: str) -> str:
    for line in text.splitlines()[:6]:
        if re.match(r"(?i)^(таблица|table|продолжение таблицы)", line.strip()):
            return line.strip()[:200]
    return ""


def extract_pages(doc: "pymupdf.Document") -> list[dict]:
    pages: list[dict] = []
    for index, page in enumerate(doc, start=1):
        raw_text = page.get_text("text") or ""
        tables_text: list[str] = []
        caption = _page_caption(raw_text)
        try:
            found = page.find_tables()
            for table in found.tables:
                rows = _table_to_rows(table)
                rendered = _render_table(rows, caption)
                if rendered:
                    tables_text.append(rendered)
        except Exception:
            pass

        text = normalize_ws(raw_text)
        if len(text) < 30:
            ocr_text = normalize_ws(ocr_page(page))
            if ocr_text:
                text = ocr_text

        pages.append(
            {
                "page": index,
                "text": text,
                "tables": tables_text,
            }
        )
    return pages


def split_page(text: str) -> list[str]:
    """Режет текст страницы на перекрывающиеся чанки по границам строк."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= CHUNK_SIZE:
        return [text]
    chunks: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + CHUNK_SIZE, length)
        if end < length:
            cut = text.rfind("\n", start + int(CHUNK_SIZE * 0.55), end)
            if cut == -1:
                cut = text.rfind(" ", start + int(CHUNK_SIZE * 0.55), end)
            if cut != -1:
                end = cut
        piece = text[start:end].strip()
        if len(piece) >= 40:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


# --------------------------------------------------------------------------
# Эмбеддинги через Ollama
# --------------------------------------------------------------------------
def ollama_alive() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def embed_texts(texts: list[str], batch_size: int = 16) -> list[list[float] | None]:
    """Батчевые эмбеддинги. Возвращает None для неудавшихся фрагментов."""
    results: list[list[float] | None] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        payload = json.dumps({"model": EMBED_MODEL, "input": batch}).encode("utf-8")
        request = urllib.request.Request(
            f"{OLLAMA_BASE_URL}/api/embed",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        data = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=180) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except Exception:
                time.sleep(1.5 * (attempt + 1))
        if not data or "embeddings" not in data:
            results.extend([None] * len(batch))
            continue
        results.extend(data["embeddings"])
    return results


def pack_vector(vector: Iterable[float]) -> bytes:
    arr = array("f", vector)
    return arr.tobytes()


def unpack_vector(blob: bytes) -> array:
    arr = array("f")
    arr.frombytes(blob)
    return arr


# --------------------------------------------------------------------------
# Основной проход
# --------------------------------------------------------------------------
def build_document(doc) -> tuple[dict, list[dict], list[dict]]:
    path = CORPUS_DIR / doc.filename
    pdf = pymupdf.open(path)
    try:
        pages = extract_pages(pdf)
        page_count = len(pdf)
    finally:
        pdf.close()

    entry = {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "filename": doc.filename,
        "kind": doc.kind,
        "pages": page_count,
        "sha256": sha256_file(path),
    }

    chunks: list[dict] = []
    for page in pages:
        number = page["page"]
        position = 0
        for piece in split_page(page["text"]):
            chunks.append(
                {
                    "doc_id": doc.doc_id,
                    "page": number,
                    "ord": position,
                    "section": "",
                    "text": piece,
                    "kind": "text",
                }
            )
            position += 1
        for table in page["tables"]:
            chunks.append(
                {
                    "doc_id": doc.doc_id,
                    "page": number,
                    "ord": position,
                    "section": "таблица",
                    "text": table,
                    "kind": "table",
                }
            )
            position += 1
    return entry, chunks, pages


def index_corpus(force: bool = False, with_embeddings: bool = True, verbose: bool = True) -> dict:
    init_db()
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()

    existing = {
        row["doc_id"]: row["sha256"]
        for row in conn.execute("SELECT doc_id, sha256 FROM documents")
    }

    stats = {"documents": 0, "skipped": 0, "chunks": 0, "embedded": 0, "ocr_pages": 0}
    pending_chunks: list[dict] = []

    for doc in CORPUS_DOCUMENTS:
        path = CORPUS_DIR / doc.filename
        if not path.exists():
            if verbose:
                print(f"[skip] нет файла: {doc.filename}")
            continue
        digest = sha256_file(path)
        if not force and existing.get(doc.doc_id) == digest:
            stats["skipped"] += 1
            continue

        if verbose:
            print(f"[index] {doc.filename}", flush=True)
        entry, chunks, pages = build_document(doc)
        with tx() as database:
            database.execute("DELETE FROM chunks WHERE doc_id = ?", (doc.doc_id,))
            database.execute("DELETE FROM pages WHERE doc_id = ?", (doc.doc_id,))
            for page in pages:
                database.execute(
                    "INSERT INTO pages(doc_id, page, text) VALUES (?,?,?)",
                    (doc.doc_id, page["page"], page["text"]),
                )
            database.execute(
                "INSERT INTO documents(doc_id, title, filename, kind, pages, sha256, indexed_at) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(doc_id) DO UPDATE SET "
                "title=excluded.title, filename=excluded.filename, kind=excluded.kind, "
                "pages=excluded.pages, sha256=excluded.sha256, indexed_at=excluded.indexed_at",
                (
                    entry["doc_id"],
                    entry["title"],
                    entry["filename"],
                    entry["kind"],
                    entry["pages"],
                    entry["sha256"],
                    now_iso(),
                ),
            )
            for chunk in chunks:
                cursor = database.execute(
                    "INSERT INTO chunks(doc_id, page, ord, section, text, kind) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        chunk["doc_id"],
                        chunk["page"],
                        chunk["ord"],
                        chunk["section"],
                        chunk["text"],
                        chunk["kind"],
                    ),
                )
                chunk["id"] = cursor.lastrowid
        stats["documents"] += 1
        stats["chunks"] += len(chunks)
        pending_chunks.extend(chunks)

    # Полная перестройка FTS (external content не используем: проще и надёжнее)
    with tx() as database:
        database.execute("DELETE FROM chunks_fts")
        database.execute(
            "INSERT INTO chunks_fts(rowid, text, section) SELECT id, text, section FROM chunks"
        )

    if with_embeddings and pending_chunks:
        if not ollama_alive():
            if verbose:
                print("[warn] Ollama недоступен — индексирую без эмбеддингов (только FTS5)")
        else:
            if verbose:
                print(f"[embed] {len(pending_chunks)} фрагментов через {EMBED_MODEL}", flush=True)
            texts = [chunk["text"] for chunk in pending_chunks]
            vectors = embed_texts(texts)
            with tx() as database:
                for chunk, vector in zip(pending_chunks, vectors):
                    if vector is None:
                        continue
                    database.execute(
                        "UPDATE chunks SET embedding = ? WHERE id = ?",
                        (pack_vector(vector), chunk["id"]),
                    )
                    stats["embedded"] += 1

    set_meta("corpus_indexed_at", now_iso())
    set_meta("chat_model", CHAT_MODEL)
    set_meta("embed_model", EMBED_MODEL)
    if verbose:
        print(f"[done] {stats}", flush=True)
    return stats


def index_status() -> dict:
    conn = get_conn()
    docs = [dict(row) for row in conn.execute("SELECT * FROM documents ORDER BY doc_id")]
    chunk_row = conn.execute(
        "SELECT COUNT(*) AS total, SUM(CASE WHEN embedding IS NOT NULL THEN 1 ELSE 0 END) AS embedded FROM chunks"
    ).fetchone()
    return {
        "documents": docs,
        "chunks": chunk_row["total"] or 0,
        "embedded": chunk_row["embedded"] or 0,
        "indexed_at": conn.execute(
            "SELECT value FROM meta WHERE key='corpus_indexed_at'"
        ).fetchone(),
    }


def rebuild_aliases() -> int:
    aliases = build_aliases()
    with tx() as conn:
        conn.execute("DELETE FROM aliases")
        conn.executemany(
            "INSERT OR REPLACE INTO aliases(alias, canonical, kind) VALUES (?,?,?)",
            [(a, c, k) for a, c, k in aliases],
        )
    return len(aliases)


if __name__ == "__main__":
    print(index_corpus(force=True))

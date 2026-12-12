"""Пересборка полного текста страниц (таблица pages).

Нужна для точных цитат: окно вокруг нужного значения может включать несколько
связанных чисел одной страницы. Запуск: python -m backend.scripts.pages
"""
from __future__ import annotations

import pymupdf

from backend.app.config import CORPUS_DIR, CORPUS_DOCUMENTS
from backend.app.db import init_db, tx
from backend.app.rag.ingest import extract_pages


def main() -> int:
    init_db()
    total = 0
    for doc in CORPUS_DOCUMENTS:
        path = CORPUS_DIR / doc.filename
        if not path.exists():
            continue
        pdf = pymupdf.open(path)
        try:
            pages = extract_pages(pdf)
        finally:
            pdf.close()
        with tx() as conn:
            conn.execute("DELETE FROM pages WHERE doc_id = ?", (doc.doc_id,))
            conn.executemany(
                "INSERT INTO pages(doc_id, page, text) VALUES (?,?,?)",
                [(doc.doc_id, page["page"], page["text"]) for page in pages],
            )
        total += len(pages)
        print(f"{doc.filename}: {len(pages)} стр.")
    print(f"Всего страниц: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

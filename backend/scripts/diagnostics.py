"""Диагностика поиска: какой FTS-запрос строится и какие фрагменты находятся.

python -m backend.scripts.diagnostics "запрос"
"""
from __future__ import annotations

import sys

from backend.app.db import get_conn, init_db
from backend.app.rag.search import _safe_fts_query
from backend.app.rag.terminology import expand_query


def main() -> int:
    query = " ".join(sys.argv[1:]) or "АК9ч кокиль термическая обработка"
    init_db()
    conn = get_conn()
    match = _safe_fts_query(expand_query(query))
    print("MATCH:", match)
    print("\nFTS hits:")
    rows = conn.execute(
        "SELECT f.rowid AS id, c.doc_id, c.page, c.kind, substr(c.text,1,90) AS head "
        "FROM chunks_fts f JOIN chunks c ON c.id = f.rowid "
        "WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT 20",
        (match,),
    ).fetchall()
    for row in rows:
        print(f"  {row['doc_id']:<16} p.{row['page']:<3} {row['kind']:<5} {row['head']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

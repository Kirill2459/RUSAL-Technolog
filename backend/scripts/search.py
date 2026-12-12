"""CLI-проверка поиска: python -m backend.scripts.search "запрос" """
from __future__ import annotations

import sys

from backend.app.db import init_db
from backend.app.rag.search import search


def main() -> int:
    query = " ".join(sys.argv[1:]) or "кронштейн прочность 320 МПа"
    init_db()
    for item in search(query, top_k=8):
        print(
            f"{item['score']:.4f}  {item['doc_short']:<28} стр.{item['page']:<3} "
            f"{item['kind']:<5} | {item['quote'][:150].replace(chr(10), ' ')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

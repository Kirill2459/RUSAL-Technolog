"""CLI-скрипт индексации корпуса.

Запуск из корня проекта:
    python -m backend.scripts.ingest            # инкрементально
    python -m backend.scripts.ingest --force    # полностью пересобрать
    python -m backend.scripts.ingest --no-embeddings
"""
from __future__ import annotations

import argparse
import sys
import time

from backend.app.db import init_db
from backend.app.rag.ingest import index_corpus, rebuild_aliases
from backend.app.rag.search import invalidate_cache


def main() -> int:
    parser = argparse.ArgumentParser(description="Индексация корпуса PDF")
    parser.add_argument("--force", action="store_true", help="пересобрать индекс полностью")
    parser.add_argument("--no-embeddings", action="store_true", help="только FTS5, без векторов")
    args = parser.parse_args()

    init_db()
    started = time.monotonic()
    stats = index_corpus(force=args.force, with_embeddings=not args.no_embeddings)
    aliases = rebuild_aliases()
    invalidate_cache()
    print(f"Готово за {time.monotonic() - started:.1f} с: {stats}, алиасов {aliases}")
    if stats["chunks"] == 0 and stats["skipped"] == 0:
        print("Индекс пуст: проверьте corpus/pdf и CORPUS_DIR", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

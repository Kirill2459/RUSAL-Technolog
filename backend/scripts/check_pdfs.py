"""Проверка отдачи всех PDF корпуса через API."""
from __future__ import annotations

import httpx

BASE = "http://127.0.0.1:8000"


def main() -> int:
    documents = httpx.get(f"{BASE}/api/documents", timeout=30).json()
    ok = 0
    for document in documents:
        response = httpx.get(
            f"{BASE}/api/documents/{document['doc_id']}/file", timeout=60
        )
        good = response.status_code == 200 and response.content[:4] == b"%PDF"
        ok += good
        print(
            ("OK  " if good else "FAIL"),
            document["doc_id"],
            response.status_code,
            len(response.content),
            response.headers.get("content-type"),
        )
    print(f"Итого: {ok} из {len(documents)}")
    return 0 if ok == len(documents) else 1


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import pytest

from backend.app.db import get_conn, init_db
from backend.app.rag.search import search


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    init_db()


@pytest.fixture(scope="session")
def indexed() -> None:
    conn = get_conn()
    row = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()
    if not row["n"]:
        pytest.skip("Корпус не проиндексирован: выполните python -m backend.scripts.ingest")


@pytest.fixture(scope="session")
def corpus_search(indexed: None):
    def _search(query: str, top_k: int = 10) -> list[dict]:
        return search(query, top_k=top_k)

    return _search

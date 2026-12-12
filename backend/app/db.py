"""SQLite-хранилище: диалоги, сообщения, источники, оценки, журнал обработки.

История и обратная связь должны переживать перезапуск приложения (п. 3.5 ТЗ),
поэтому всё пишется в файл БД, а не в память процесса.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import DB_PATH

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS dialogs (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    user        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id          TEXT PRIMARY KEY,
    dialog_id   TEXT NOT NULL REFERENCES dialogs(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,              -- user | assistant
    content     TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'done', -- pending | running | done | error
    error       TEXT,
    duration_ms INTEGER,
    model       TEXT,
    meta        TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_dialog ON messages(dialog_id, created_at);

CREATE TABLE IF NOT EXISTS sources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id  TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    ord         INTEGER NOT NULL,
    doc_id      TEXT NOT NULL,
    page        INTEGER NOT NULL,
    quote       TEXT NOT NULL,
    section     TEXT,
    verified    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sources_message ON sources(message_id, ord);

CREATE TABLE IF NOT EXISTS feedback (
    id          TEXT PRIMARY KEY,
    message_id  TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    verdict     TEXT NOT NULL,              -- suitable | unsuitable
    comment     TEXT NOT NULL DEFAULT '',
    user        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS processing_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id  TEXT,
    dialog_id   TEXT,
    stage       TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    ts          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_log_message ON processing_log(message_id);

-- Индекс корпуса -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    doc_id      TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    filename    TEXT NOT NULL,
    kind        TEXT NOT NULL,
    pages       INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    indexed_at  TEXT
);

CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id      TEXT NOT NULL REFERENCES documents(doc_id),
    page        INTEGER NOT NULL,
    ord         INTEGER NOT NULL,
    section     TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'text', -- text | table
    embedding   BLOB
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc_page ON chunks(doc_id, page);

-- Полный текст страницы: нужен для точных цитат и проверки по странице
CREATE TABLE IF NOT EXISTS pages (
    doc_id      TEXT NOT NULL,
    page        INTEGER NOT NULL,
    text        TEXT NOT NULL,
    PRIMARY KEY (doc_id, page)
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, section, tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS aliases (
    alias       TEXT PRIMARY KEY,
    canonical   TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'alloy'
);

CREATE TABLE IF NOT EXISTS meta (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def get_conn() -> sqlite3.Connection:
    """Соединение на поток (uvicorn держит несколько воркеров потоков)."""
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tx() as conn:
        conn.executescript(SCHEMA)


def log_stage(stage: str, detail: str = "", message_id: str | None = None,
              dialog_id: str | None = None) -> None:
    try:
        with tx() as conn:
            conn.execute(
                "INSERT INTO processing_log(message_id, dialog_id, stage, detail, ts) VALUES (?,?,?,?,?)",
                (message_id, dialog_id, stage, detail[:4000], now_iso()),
            )
    except sqlite3.Error:
        # журнал обработки не должен ломать основной сценарий
        pass


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def get_meta(key: str, default: str | None = None) -> str | None:
    conn = get_conn()
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(key: str, value: str) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

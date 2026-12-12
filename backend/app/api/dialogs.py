"""Диалоги, сообщения, журнал и экспертная оценка."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from ..config import DOC_BY_ID
from ..db import get_conn, now_iso, tx
from ..models import (
    DialogCreate,
    DialogDetail,
    DialogOut,
    FeedbackCreate,
    MessageOut,
    SourceOut,
)

router = APIRouter(prefix="/api", tags=["dialogs"])


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _dialog_row(row) -> DialogOut:
    return DialogOut(**dict(row))


@router.post("/dialogs", response_model=DialogOut)
def create_dialog(payload: DialogCreate) -> DialogOut:
    dialog_id = _new_id("dlg")
    timestamp = now_iso()
    title = (payload.title or "Новый диалог").strip()[:200]
    with tx() as conn:
        conn.execute(
            "INSERT INTO dialogs(id, title, user, created_at, updated_at) VALUES (?,?,?,?,?)",
            (dialog_id, title, payload.user, timestamp, timestamp),
        )
    return DialogOut(
        id=dialog_id,
        title=title,
        user=payload.user,
        created_at=timestamp,
        updated_at=timestamp,
        message_count=0,
    )


@router.get("/dialogs", response_model=list[DialogOut])
def list_dialogs(user: str | None = Query(default=None), limit: int = Query(default=100, le=500)) -> list[DialogOut]:
    conn = get_conn()
    params: list[object] = []
    where = ""
    if user:
        where = "WHERE d.user = ?"
        params.append(user)
    rows = conn.execute(
        f"""
        SELECT d.*,
               (SELECT COUNT(*) FROM messages m WHERE m.dialog_id = d.id) AS message_count,
               (SELECT m.status FROM messages m WHERE m.dialog_id = d.id
                 AND m.role = 'assistant' ORDER BY m.created_at DESC LIMIT 1) AS last_status,
               (SELECT m.content FROM messages m WHERE m.dialog_id = d.id
                 AND m.role = 'user' ORDER BY m.created_at ASC LIMIT 1) AS last_question,
               (SELECT f.verdict FROM feedback f
                 JOIN messages m ON m.id = f.message_id
                 WHERE m.dialog_id = d.id ORDER BY f.created_at DESC LIMIT 1) AS feedback_verdict
        FROM dialogs d
        {where}
        ORDER BY d.updated_at DESC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()
    return [DialogOut(**dict(row)) for row in rows]


def _message_out(row, sources: list[SourceOut], feedback: dict | None) -> MessageOut:
    return MessageOut(
        id=row["id"],
        role=row["role"],
        content=row["content"],
        status=row["status"],
        error=row["error"],
        duration_ms=row["duration_ms"],
        created_at=row["created_at"],
        model=row["model"],
        sources=sources,
        feedback=feedback,
    )


@router.get("/dialogs/{dialog_id}", response_model=DialogDetail)
def get_dialog(dialog_id: str) -> DialogDetail:
    conn = get_conn()
    dialog = conn.execute("SELECT * FROM dialogs WHERE id = ?", (dialog_id,)).fetchone()
    if dialog is None:
        raise HTTPException(status_code=404, detail="Диалог не найден")

    messages = []
    for row in conn.execute(
        "SELECT * FROM messages WHERE dialog_id = ? ORDER BY created_at, rowid", (dialog_id,)
    ).fetchall():
        sources = []
        for source in conn.execute(
            "SELECT * FROM sources WHERE message_id = ? ORDER BY ord", (row["id"],)
        ).fetchall():
            doc = DOC_BY_ID.get(source["doc_id"])
            sources.append(
                SourceOut(
                    ord=source["ord"],
                    doc_id=source["doc_id"],
                    doc_title=doc.title if doc else source["doc_id"],
                    doc_short=doc.short if doc else source["doc_id"],
                    filename=doc.filename if doc else "",
                    page=source["page"],
                    quote=source["quote"],
                    section=source["section"] or "",
                    verified=bool(source["verified"]),
                )
            )
        feedback_row = conn.execute(
            "SELECT verdict, comment, user, created_at FROM feedback WHERE message_id = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        feedback = dict(feedback_row) if feedback_row else None
        messages.append(_message_out(row, sources, feedback))

    return DialogDetail(
        id=dialog["id"],
        title=dialog["title"],
        user=dialog["user"],
        created_at=dialog["created_at"],
        updated_at=dialog["updated_at"],
        message_count=len(messages),
        messages=messages,
    )


@router.delete("/dialogs/{dialog_id}")
def delete_dialog(dialog_id: str) -> dict:
    with tx() as conn:
        conn.execute("DELETE FROM dialogs WHERE id = ?", (dialog_id,))
    return {"ok": True}


@router.post("/messages/{message_id}/feedback")
def save_feedback(message_id: str, payload: FeedbackCreate) -> dict:
    conn = get_conn()
    message = conn.execute(
        "SELECT id FROM messages WHERE id = ? AND role = 'assistant'", (message_id,)
    ).fetchone()
    if message is None:
        raise HTTPException(status_code=404, detail="Ответ не найден")

    feedback_id = _new_id("fb")
    timestamp = now_iso()
    with tx() as database:
        database.execute(
            "DELETE FROM feedback WHERE message_id = ?", (message_id,)
        )
        database.execute(
            "INSERT INTO feedback(id, message_id, verdict, comment, user, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (feedback_id, message_id, payload.verdict, payload.comment, payload.user, timestamp),
        )
        database.execute(
            "UPDATE dialogs SET updated_at = ? WHERE id = (SELECT dialog_id FROM messages WHERE id = ?)",
            (timestamp, message_id),
        )
    return {
        "id": feedback_id,
        "message_id": message_id,
        "verdict": payload.verdict,
        "comment": payload.comment,
        "user": payload.user,
        "created_at": timestamp,
    }


@router.get("/journal/log")
def journal_log(limit: int = Query(default=200, le=1000)) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, message_id, dialog_id, stage, detail, ts FROM processing_log "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def touch_dialog(dialog_id: str, title: str | None = None) -> None:
    """Обновляет карточку диалога; заголовок берётся из первого запроса."""
    with tx() as conn:
        dialog = conn.execute(
            "SELECT title FROM dialogs WHERE id = ?", (dialog_id,)
        ).fetchone()
        if dialog is None:
            raise HTTPException(status_code=404, detail="Диалог не найден")
        new_title = title if title else dialog["title"]
        conn.execute(
            "UPDATE dialogs SET updated_at = ?, title = ? WHERE id = ?",
            (now_iso(), new_title, dialog_id),
        )


def title_from_question(question: str) -> str:
    cleaned = " ".join(question.split())
    if len(cleaned) <= 90:
        return cleaned
    return cleaned[:87].rsplit(" ", 1)[0] + "…"

"""Потоковая обработка запроса (SSE) и повтор при ошибке.

Запрос пользователя сохраняется ДО обращения к модели. Если модель или поиск
падают, карточка остаётся в журнале со статусом error и кнопкой «Повторить»
(п. 3.5–3.6, сценарий «Ошибка обработки»).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..db import get_conn, log_stage, now_iso, tx
from ..models import MessageCreate
from ..rag.pipeline import run_answer
from .dialogs import title_from_question, touch_dialog

router = APIRouter(prefix="/api", tags=["chat"])


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _history(dialog_id: str) -> list[dict]:
    conn = get_conn()
    return [
        dict(row)
        for row in conn.execute(
            "SELECT id, role, content, status, created_at FROM messages "
            "WHERE dialog_id = ? AND status = 'done' ORDER BY created_at, rowid",
            (dialog_id,),
        ).fetchall()
    ]


def _previous_user_messages(dialog_id: str, exclude_id: str | None = None) -> list[str]:
    messages = _history(dialog_id)
    return [
        message["content"]
        for message in messages
        if message["role"] == "user" and message["id"] != exclude_id
    ]


def _insert_user_message(dialog_id: str, text: str) -> str:
    message_id = _new_id("msg")
    with tx() as conn:
        conn.execute(
            "INSERT INTO messages(id, dialog_id, role, content, status, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (message_id, dialog_id, "user", text, "done", now_iso()),
        )
    return message_id


def _insert_assistant_placeholder(dialog_id: str) -> str:
    message_id = _new_id("msg")
    with tx() as conn:
        conn.execute(
            "INSERT INTO messages(id, dialog_id, role, content, status, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (message_id, dialog_id, "assistant", "", "running", now_iso()),
        )
    return message_id


def _save_sources(message_id: str, sources: list[dict]) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM sources WHERE message_id = ?", (message_id,))
        for source in sources:
            conn.execute(
                "INSERT INTO sources(message_id, ord, doc_id, page, quote, section, verified) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    message_id,
                    source["ord"],
                    source["doc_id"],
                    source["page"],
                    source["quote"],
                    source.get("section", ""),
                    1 if source.get("verified") else 0,
                ),
            )


def _save_success(message_id: str, dialog_id: str, result: dict, model: str) -> None:
    _save_sources(message_id, result["sources"])
    with tx() as conn:
        conn.execute(
            "UPDATE messages SET content = ?, status = 'done', error = NULL, "
            "duration_ms = ?, model = ? WHERE id = ?",
            (result["text"], result["duration_ms"], model, message_id),
        )
    touch_dialog(dialog_id)
    log_stage(
        "answer_done",
        f"duration_ms={result['duration_ms']} sources={len(result['sources'])} "
        f"unverified={len(result.get('unverified_numbers', []))}",
        message_id=message_id,
        dialog_id=dialog_id,
    )


def _save_error(message_id: str, dialog_id: str, error: str, duration_ms: int) -> None:
    with tx() as conn:
        conn.execute(
            "UPDATE messages SET status = 'error', error = ?, duration_ms = ? WHERE id = ?",
            (error[:2000], duration_ms, message_id),
        )
    log_stage("answer_error", error, message_id=message_id, dialog_id=dialog_id)


async def _stream(dialog_id: str, assistant_id: str, question: str,
                  previous: list[str]) -> AsyncIterator[str]:
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def emit(event: dict) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, event)

    def work() -> None:
        try:
            result = run_answer(question, previous, on_event=emit)
            emit({"type": "final", "result": result})
        except Exception as exc:  # noqa: BLE001 - ошибка должна дойти до UI
            emit({"type": "error", "error": str(exc) or exc.__class__.__name__})
        finally:
            emit({"type": "_end"})

    task = asyncio.create_task(asyncio.to_thread(work))

    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            kind = event.get("type")
            if kind == "_end":
                break
            if kind == "token":
                yield _sse({"type": "token", "text": event["text"]})
            elif kind == "stage":
                log_stage(
                    event.get("stage", "stage"),
                    event.get("message", ""),
                    message_id=assistant_id,
                    dialog_id=dialog_id,
                )
                yield _sse(event)
            elif kind == "final":
                result = event["result"]
                _save_success(assistant_id, dialog_id, result, result.get("model") or "")
                yield _sse(
                    {
                        "type": "final",
                        "message_id": assistant_id,
                        "content": result["text"],
                        "sources": result["sources"],
                        "duration_ms": result["duration_ms"],
                        "retrieval_ms": result["retrieval_ms"],
                        "generation_ms": result["generation_ms"],
                        "unverified_numbers": result.get("unverified_numbers", []),
                        "out_of_scope": result.get("out_of_scope", False),
                    }
                )
            elif kind == "error":
                _save_error(assistant_id, dialog_id, str(event.get("error")), 0)
                yield _sse(
                    {
                        "type": "error",
                        "message_id": assistant_id,
                        "error": str(event.get("error")),
                    }
                )
    finally:
        if not task.done():
            task.cancel()


@router.post("/dialogs/{dialog_id}/messages")
async def post_message(dialog_id: str, payload: MessageCreate) -> StreamingResponse:
    conn = get_conn()
    dialog = conn.execute("SELECT id, title FROM dialogs WHERE id = ?", (dialog_id,)).fetchone()
    if dialog is None:
        raise HTTPException(status_code=404, detail="Диалог не найден")

    previous = _previous_user_messages(dialog_id)
    user_message_id = _insert_user_message(dialog_id, payload.text)
    assistant_id = _insert_assistant_placeholder(dialog_id)
    if dialog["title"] in ("", "Новый диалог"):
        touch_dialog(dialog_id, title_from_question(payload.text))
    log_stage("message_received", payload.text[:2000], message_id=user_message_id, dialog_id=dialog_id)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

    async def generator() -> AsyncIterator[str]:
        yield _sse(
            {
                "type": "start",
                "user_message_id": user_message_id,
                "assistant_message_id": assistant_id,
                "dialog_id": dialog_id,
            }
        )
        async for chunk in _stream(dialog_id, assistant_id, payload.text, previous):
            yield chunk

    return StreamingResponse(generator(), media_type="text/event-stream", headers=headers)


@router.post("/messages/{message_id}/retry")
async def retry_message(message_id: str) -> StreamingResponse:
    conn = get_conn()
    message = conn.execute(
        "SELECT * FROM messages WHERE id = ? AND role = 'assistant'", (message_id,)
    ).fetchone()
    if message is None:
        raise HTTPException(status_code=404, detail="Ответ не найден")

    dialog_id = message["dialog_id"]
    previous_messages = _history(dialog_id)
    question = ""
    for item in reversed(previous_messages):
        if item["role"] == "user" and item["created_at"] <= message["created_at"]:
            question = item["content"]
            break
    if not question:
        raise HTTPException(status_code=400, detail="Не найден исходный запрос")

    previous = [
        item["content"]
        for item in previous_messages
        if item["role"] == "user" and item["id"] != "" and item["content"] != question
    ]
    with tx() as database:
        database.execute(
            "UPDATE messages SET status = 'running', content = '', error = NULL, duration_ms = NULL "
            "WHERE id = ?",
            (message_id,),
        )
        database.execute("DELETE FROM sources WHERE message_id = ?", (message_id,))
    log_stage("retry", question[:500], message_id=message_id, dialog_id=dialog_id)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

    async def generator() -> AsyncIterator[str]:
        yield _sse({"type": "start", "assistant_message_id": message_id, "dialog_id": dialog_id, "retry": True})
        async for chunk in _stream(dialog_id, message_id, question, previous):
            yield chunk

    return StreamingResponse(generator(), media_type="text/event-stream", headers=headers)

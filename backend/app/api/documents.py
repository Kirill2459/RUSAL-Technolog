"""Справочник корпуса и отдача исходных PDF (открыть источник из интерфейса)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from ..config import CORPUS_DIR, CORPUS_DOCUMENTS, DOC_BY_ID
from ..db import get_conn
from ..rag.llm import CHAT_MODEL, list_models, model_available
from ..rag.search import index_health

router = APIRouter(prefix="/api", tags=["corpus"])


@router.get("/documents")
def list_documents() -> list[dict]:
    conn = get_conn()
    indexed = {
        row["doc_id"]: row
        for row in conn.execute("SELECT doc_id, pages, indexed_at, sha256 FROM documents")
    }
    result = []
    for doc in CORPUS_DOCUMENTS:
        row = indexed.get(doc.doc_id)
        result.append(
            {
                "doc_id": doc.doc_id,
                "title": doc.title,
                "short": doc.short,
                "filename": doc.filename,
                "kind": doc.kind,
                "note": doc.note,
                "pages": row["pages"] if row else None,
                "indexed_at": row["indexed_at"] if row else None,
                "available": (CORPUS_DIR / doc.filename).exists(),
            }
        )
    return result


@router.get("/documents/{doc_id}/file")
def get_document_file(doc_id: str) -> FileResponse:
    doc = DOC_BY_ID.get(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Документ не найден")
    path = CORPUS_DIR / doc.filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Файл документа отсутствует")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=doc.filename,
        headers={"Content-Disposition": f'inline; filename="{doc.filename}"'},
    )


@router.get("/documents/{doc_id}/page/{page}")
def get_page_text(doc_id: str, page: int) -> dict:
    conn = get_conn()
    rows = conn.execute(
        "SELECT text, kind, section FROM chunks WHERE doc_id = ? AND page = ? ORDER BY ord",
        (doc_id, page),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Страница не найдена в индексе")
    return {
        "doc_id": doc_id,
        "page": page,
        "blocks": [dict(row) for row in rows],
    }


@router.get("/health")
def health() -> JSONResponse:
    search_state = index_health()
    models = list_models()
    payload = {
        "status": "ok" if search_state.get("ready") and models else "degraded",
        "search": search_state,
        "llm": {
            "model": CHAT_MODEL,
            "available": model_available(),
            "models": models,
        },
    }
    code = 200 if payload["status"] == "ok" else 503
    return JSONResponse(payload, status_code=code)

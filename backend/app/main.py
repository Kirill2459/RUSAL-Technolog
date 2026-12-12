"""FastAPI-приложение «РУСАЛ-Технолог»."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import chat, dialogs, documents
from .config import CORS_ORIGINS, DATA_DIR, PROJECT_ROOT
from .db import init_db
from .rag.ingest import index_status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("rusal")


def _warm_up_model() -> None:
    """Заранее загружает модель в VRAM, чтобы первый ответ уложился в 60 с."""
    try:
        from .rag.llm import chat, model_available

        if not model_available():
            logger.warning("Локальная модель не найдена в Ollama — прогрев пропущен")
            return
        chat([{"role": "user", "content": "Ответь одним словом: готов"}],
             num_predict=8, timeout=180)
        logger.info("Модель прогрета")
    except Exception as exc:  # noqa: BLE001 - прогрев не должен мешать запуску
        logger.warning("Не удалось прогреть модель: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    status = index_status()
    logger.info(
        "Индекс: документов=%s, фрагментов=%s, с эмбеддингами=%s",
        len(status["documents"]),
        status["chunks"],
        status["embedded"],
    )
    if not status["documents"]:
        logger.warning(
            "Корпус не проиндексирован. Выполните: python -m backend.scripts.ingest"
        )
    threading.Thread(target=_warm_up_model, name="llm-warmup", daemon=True).start()
    yield


app = FastAPI(
    title="РУСАЛ-Технолог",
    description="Ассистент технолога-литейщика: подбор продукции РУСАЛ по корпусу документов",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dialogs.router)
app.include_router(chat.router)
app.include_router(documents.router)

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str) -> FileResponse:
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")


@app.get("/")
async def root() -> dict:
    return {
        "app": "РУСАЛ-Технолог",
        "docs": "/docs",
        "frontend": "собранный интерфейс не найден — запустите npm run build в frontend/",
    }

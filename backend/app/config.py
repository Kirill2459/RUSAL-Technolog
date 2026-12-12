"""Конфигурация приложения.

Все значения читаются из переменных окружения (см. .env.example).
Приложение спроектировано для локального развёртывания: LLM и эмбеддинги
доступны только на localhost, наружу не ходит ни один запрос.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(_env("DATA_DIR", str(PROJECT_ROOT / "data")))
CORPUS_DIR = Path(_env("CORPUS_DIR", str(PROJECT_ROOT / "corpus" / "pdf")))
DB_PATH = Path(_env("DB_PATH", str(DATA_DIR / "app.db")))
INDEX_DIR = Path(_env("INDEX_DIR", str(DATA_DIR / "index")))

OLLAMA_BASE_URL = _env("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
CHAT_MODEL = _env("CHAT_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
EMBED_MODEL = _env("EMBED_MODEL", "bge-m3")

# Бюджеты времени (секунды). Полный ответ обязан уложиться в 60 с по ТЗ,
# поэтому внутренний бюджет ниже: 48 с на генерацию + запас на рендер.
ANSWER_TIMEOUT_S = _env_float("ANSWER_TIMEOUT_S", 48.0)
LLM_NUM_CTX = _env_int("LLM_NUM_CTX", 12288)
LLM_NUM_PREDICT = _env_int("LLM_NUM_PREDICT", 900)
LLM_TEMPERATURE = _env_float("LLM_TEMPERATURE", 0.1)

# Поиск
RETRIEVE_TOP_K = _env_int("RETRIEVE_TOP_K", 16)
RETRIEVE_CANDIDATES = _env_int("RETRIEVE_CANDIDATES", 60)
MAX_CONTEXT_CHARS = _env_int("MAX_CONTEXT_CHARS", 26000)

# OCR: включается только для страниц без текстового слоя
OCR_ENABLED = _env("OCR_ENABLED", "1") == "1"
TESSERACT_CMD = _env("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")

# Демонстрационные профили (полноценная авторизация по ТЗ не требуется)
DEMO_USERS = ("Технолог", "Инженер ОТК")

CORS_ORIGINS = [
    origin.strip()
    for origin in _env(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip()
]


@dataclass(frozen=True)
class CorpusDocument:
    doc_id: str
    title: str
    filename: str
    kind: str  # standard | catalog | specification
    short: str = ""
    note: str = ""


# Манифест корпуса: 14 документов, выданных организаторами.
# Порядок и названия соответствуют материалу «Условия задачи».
CORPUS_DOCUMENTS: tuple[CorpusDocument, ...] = (
    CorpusDocument(
        "gost1583",
        "ГОСТ 1583-93. Сплавы алюминиевые литейные. Технические условия",
        "ГОСТ 1583-93.pdf",
        "standard",
        "ГОСТ 1583-93",
        "Состав, свойства и режимы термической обработки литейных сплавов",
    ),
    CorpusDocument(
        "gost4784",
        "ГОСТ 4784-2019. Сплавы алюминия деформируемые. Марки",
        "ГОСТ 4784-2019.pdf",
        "standard",
        "ГОСТ 4784-2019",
        "Марки и химический состав деформируемых сплавов",
    ),
    CorpusDocument(
        "gost11069",
        "ГОСТ 11069-2019. Алюминий первичный. Марки",
        "ГОСТ 11069-2019.pdf",
        "standard",
        "ГОСТ 11069-2019",
        "Марки и химический состав первичного алюминия",
    ),
    CorpusDocument(
        "gost13843",
        "ГОСТ 13843-2019. Катанка из алюминия. Технические условия",
        "ГОСТ 13843-2019.pdf",
        "standard",
        "ГОСТ 13843-2019",
        "Требования к алюминиевой катанке",
    ),
    CorpusDocument(
        "gost745",
        "ГОСТ 745-2014. Фольга алюминиевая. Технические условия",
        "ГОСТ 00745-2014.pdf",
        "standard",
        "ГОСТ 745-2014",
        "Требования к алюминиевой фольге",
    ),
    CorpusDocument(
        "gost26251",
        "ГОСТ 26251-84. Протекторы из алюминиевых сплавов. Технические условия",
        "ГОСТ 26251-84.pdf",
        "standard",
        "ГОСТ 26251-84",
        "Требования к протекторам",
    ),
    CorpusDocument(
        "gostr53777",
        "ГОСТ Р 53777-2010. Лигатуры алюминиевые. Технические условия",
        "ГОСТ Р 53777-2010.pdf",
        "standard",
        "ГОСТ Р 53777-2010",
        "Требования к алюминиевым лигатурам",
    ),
    CorpusDocument(
        "gost9301",
        "ГОСТ 9.301-2025. Покрытия металлические и неметаллические неорганические",
        "ГОСТ 9.301-2025.pdf",
        "standard",
        "ГОСТ 9.301-2025",
        "Общие требования к покрытиям",
    ),
    CorpusDocument(
        "gost1497",
        "ГОСТ 1497-2023. Металлы. Методы испытаний на растяжение",
        "ГОСТ 1497-2023.pdf",
        "standard",
        "ГОСТ 1497-2023",
        "Методы испытаний на растяжение",
    ),
    CorpusDocument(
        "rusal_katanka",
        "«РУСАЛ. Катанка». Продуктовый каталог",
        "РУСАЛ КАТАНКА Каталог.pdf",
        "catalog",
        "Каталог «РУСАЛ. Катанка»",
        "Сплавы, диаметры, свойства и площадки по катанке",
    ),
    CorpusDocument(
        "maxiflow6060",
        "Спецификация MaxiFlow 6060",
        "Rusal_MaxiFlow_6060_RU.pdf",
        "specification",
        "MaxiFlow 6060",
        "Цилиндрические слитки 6060",
    ),
    CorpusDocument(
        "maxiflow6063",
        "Спецификация MaxiFlow 6063",
        "Rusal_MaxiFlow_6063_RU.pdf",
        "specification",
        "MaxiFlow 6063",
        "Цилиндрические слитки 6063",
    ),
    CorpusDocument(
        "maxiflow6360",
        "Спецификация MaxiFlow 6360",
        "Rusal_MaxiFlow_6360_RU.pdf",
        "specification",
        "MaxiFlow 6360",
        "Цилиндрические слитки 6360",
    ),
    CorpusDocument(
        "rusal_catalogue",
        "RUSAL Product Catalogue 2020/2019",
        "RusAl_Prod_Catalogue_2020_2019.pdf",
        "catalog",
        "RUSAL Product Catalogue 2020/2019",
        "Продуктовый портфель, диаметры слитков, площадки",
    ),
)

DOC_BY_ID: dict[str, CorpusDocument] = {doc.doc_id: doc for doc in CORPUS_DOCUMENTS}

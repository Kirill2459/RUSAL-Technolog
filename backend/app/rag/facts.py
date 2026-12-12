"""Структурный разбор таблицы 2 ГОСТ 1583-93 (прочностные характеристики).

Это не «готовый ответ», а извлечение числовых строк из корпуса: марка, способ
литья, вид термообработки и временное сопротивление разрыву с номером страницы.
Результат используется, чтобы модель не пропускала подходящие марки в длинной
таблице, и чтобы проверить числовые ограничения запроса.

ТЗ (п. 6.1) прямо допускает сочетание языковой модели с алгоритмами извлечения
требований, фильтрации и проверки числовых ограничений.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..db import get_conn
from .terminology import ALLOY_FAMILY, CAST_ALLOY_ALIASES, normalize_text

STRENGTH_RE = re.compile(r"^(\d{2,4})\s*\(\s*(\d{1,2}[.,]\d)\s*\)$")
TREATMENT_RE = re.compile(r"^Т\s?[0-9A-Za-zА-Яа-я]{1,4}$")
CASTING_CELL_RE = re.compile(r"^[3ВКДПМЗ3вкдпмз,\s]+$")
ALLOY_RE = re.compile(
    r"^([А-ЯA-Z][А-ЯA-Zа-яa-z]{1,6}\d{0,3}[а-яa-z]?)\s*(?:\(([^)]+)\))?$"
)

CASTING_CANON = {
    "3": "3",
    "В": "В",
    "К": "К",
    "Д": "Д",
    "ПД": "Д",
    "КМ": "К",
    "ЗМ": "3",
    "ВМ": "В",
}


@dataclass(frozen=True)
class StrengthRow:
    alloy: str
    casting: str
    treatment: str
    mpa: int
    kgf: str
    page: int


def _canon_alloy(token: str) -> str | None:
    normalized = normalize_text(token)
    normalized = re.sub(r"\s+", "", normalized)
    for canonical in ALLOY_FAMILY:
        if normalize_text(canonical).replace(" ", "") == normalized:
            return canonical
    for alias, canonical in CAST_ALLOY_ALIASES.items():
        if alias == normalized:
            return canonical
    if re.fullmatch(r"[А-ЯA-Z][А-Яа-яA-Za-z]{1,8}\d{0,3}[а-яa-z]?", token.strip()):
        return token.strip()
    return None


def _split_codes(cell: str) -> list[str]:
    codes: list[str] = []
    for part in re.split(r"[,\s]+", cell.strip()):
        code = CASTING_CANON.get(part.upper().replace(" ", ""))
        if code and code not in codes:
            codes.append(code)
    return codes


def parse_table2() -> list[StrengthRow]:
    """Разбирает страницы 17–20 ГОСТ 1583-93 в записи «марка/литьё/ТО/МПа»."""
    conn = get_conn()
    rows: list[StrengthRow] = []
    for page in (17, 18, 19, 20):
        chunks = conn.execute(
            "SELECT text FROM chunks WHERE doc_id='gost1583' AND page=? ORDER BY ord",
            (page,),
        ).fetchall()
        if not chunks:
            continue
        text = "\n".join(chunk["text"] for chunk in chunks)
        tokens = [line.strip() for line in text.splitlines() if line.strip()]

        current_alloy: str | None = None
        pending_codes: list[str] = []
        pending_treatment = ""

        for index, token in enumerate(tokens):
            alloy = _canon_alloy(token.split("(")[0]) if len(token) <= 20 else None
            if alloy:
                current_alloy = alloy
                pending_codes, pending_treatment = [], ""
                # «АК8л(АЛ34)» и «АК8л (АЛ34)»
                if "(" not in token and index + 1 < len(tokens) and tokens[index + 1].startswith("("):
                    continue
                continue

            if CASTING_CELL_RE.match(token) and any(
                char.isdigit() or char.upper() in "ВКДПМЗ" for char in token
            ):
                codes = _split_codes(token)
                if codes:
                    pending_codes = codes
                continue

            if TREATMENT_RE.match(token):
                pending_treatment = token.replace(" ", "")
                continue

            match = STRENGTH_RE.match(token.replace(" ", ""))
            if match and current_alloy and pending_codes:
                mpa = int(match.group(1))
                for code in pending_codes:
                    rows.append(
                        StrengthRow(
                            alloy=current_alloy,
                            casting=code,
                            treatment=pending_treatment or "—",
                            mpa=mpa,
                            kgf=match.group(2).replace(".", ","),
                            page=page,
                        )
                    )
                pending_treatment = ""

        # схлопываем дубли одинаковых значений (перекрытие чанков)
        deduped: list[StrengthRow] = []
        seen: set[tuple[str, str, str, int, int]] = set()
        for row in rows:
            key = (row.alloy, row.casting, row.treatment, row.mpa, row.page)
            if key not in seen:
                seen.add(key)
                deduped.append(row)
        rows = deduped
    return rows


def candidates(rows: list[StrengthRow], min_mpa: float, casting: str | None,
               limit: int = 8) -> dict:
    """Подбирает строки, удовлетворяющие требованию, и фиксирует максимум."""
    pool = [row for row in rows if casting is None or row.casting == casting]
    if not pool:
        return {"options": [], "below": [], "max": None, "pool_empty": True}

    passing = sorted([row for row in pool if row.mpa >= min_mpa], key=lambda r: r.mpa, reverse=True)
    below = sorted([row for row in pool if row.mpa < min_mpa], key=lambda r: r.mpa, reverse=True)
    return {
        "options": passing[:limit],
        "below": below[:3],
        "max": passing[0] if passing else (below[0] if below else None),
        "pool_empty": False,
    }


def format_brief(rows: list[StrengthRow], min_mpa: float, casting: str | None,
                 casting_label: str = "") -> tuple[str, list[StrengthRow]]:
    """Текстовая справка для модели + записи, которые нужно процитировать."""
    result = candidates(rows, min_mpa, casting)
    if result["pool_empty"]:
        return "", []
    options: list[StrengthRow] = result["options"]
    lines: list[str] = []
    label = casting_label or ("способ литья " + casting if casting else "")
    if options:
        lines.append(
            f"Строки таблицы 2 ГОСТ 1583-93, где временное сопротивление разрыву "
            f"не менее {min_mpa:g} МПа ({label}):"
        )
        for row in options:
            lines.append(
                f"  • {row.alloy}, литьё {row.casting}, {row.treatment} — "
                f"{row.mpa} МПа ({row.kgf} кгс/мм²), стр. {row.page}"
            )
    else:
        top = result["max"]
        lines.append(
            f"Ни одна строка таблицы 2 ГОСТ 1583-93 для {label or 'указанных условий'} "
            f"не достигает {min_mpa:g} МПа."
        )
        if top:
            lines.append(
                f"  Максимальное подтверждённое значение: {top.alloy}, литьё {top.casting}, "
                f"{top.treatment} — {top.mpa} МПа ({top.kgf} кгс/мм²), стр. {top.page}."
            )
            lines.append(
                "  Это меньше требования: по данным корпуса изготовление с такой "
                "прочностью для данного способа литья не подтверждается."
            )
        options = result["below"][:3]
    return "\n".join(lines), options

"""Прогон контрольных запросов через работающее приложение.

Запуск (backend должен быть запущен):
    python -m backend.scripts.eval_queries

Скрипт создаёт новые диалоги (запрос № 4 — продолжение диалога № 1), сохраняет
фактические ответы, источники и время и формирует docs/report.md.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "eval"
REPORT = ROOT / "docs" / "report.md"

QUERIES = [
    (
        1,
        "Нужен сплав для литого кронштейна: предел прочности не менее 320 МПа, "
        "важна свариваемость и стойкость к атмосферной коррозии. Что предложишь?",
        "new",
    ),
    (
        2,
        "Нужен цилиндрический слиток диаметром 254 мм из сплава 6063 для прессования "
        "профилей. Кто его выпускает, какая длина поставляется и какие допуски?",
        "new",
    ),
    (
        3,
        "Нужна алюминиевая катанка диаметром 9,5 мм для производства сварочной проволоки. "
        "Какие сплавы есть, какие свойства и по какому стандарту она нормируется?",
        "new",
    ),
    (
        4,
        "Тот же кронштейн, но литьё в песчаные формы и прочность не менее 380 МПа. "
        "Что можешь предложить по ГОСТ?",
        "continue_1",
    ),
    (
        5,
        "Дай режим литья в кокиль и режим термической обработки для сплава АК9ч — "
        "нужен техпроцесс на отливку.",
        "new",
    ),
]


def stream(client: httpx.Client, dialog_id: str, text: str, user: str) -> dict:
    final: dict = {}
    started = time.monotonic()
    with client.stream(
        "POST", f"{BASE}/api/dialogs/{dialog_id}/messages",
        json={"text": text, "user": user}, timeout=180,
    ) as response:
        response.raise_for_status()
        buffer = ""
        for chunk in response.iter_text():
            buffer += chunk
            while "\n\n" in buffer:
                block, buffer = buffer.split("\n\n", 1)
                for line in block.splitlines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if event["type"] == "final":
                        final = event
                    elif event["type"] == "error":
                        final = {"error": event.get("error")}
    final["wall_ms"] = int((time.monotonic() - started) * 1000)
    return final


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    dialogs: dict[int, str] = {}

    with httpx.Client(timeout=180) as client:
        for number, text, mode in QUERIES:
            if mode == "new" or number not in dialogs:
                created = client.post(f"{BASE}/api/dialogs", json={"user": "Технолог"}).json()
                dialogs[number] = created["id"]
            dialog_id = dialogs[number] if mode == "new" else dialogs[4 if number == 4 else number]
            if number == 4:
                dialog_id = dialogs[1]

            print(f"[{number}] {text[:70]}…", file=sys.stderr, flush=True)
            event = stream(client, dialog_id, text, "Технолог")
            results.append(
                {
                    "number": number,
                    "query": text,
                    "dialog_id": dialog_id,
                    "mode": mode,
                    "content": event.get("content", ""),
                    "sources": event.get("sources", []),
                    "duration_ms": event.get("duration_ms"),
                    "wall_ms": event.get("wall_ms"),
                    "retrieval_ms": event.get("retrieval_ms"),
                    "generation_ms": event.get("generation_ms"),
                    "unverified_numbers": event.get("unverified_numbers", []),
                    "error": event.get("error"),
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                }
            )
            try:
                logs = client.get(f"{BASE}/api/journal/log?limit=1000").json()
                results[-1]["log"] = [
                    item for item in logs if item.get("dialog_id") == dialog_id
                ]
            except Exception:
                results[-1]["log"] = []
            print(
                f"    время: {event.get('duration_ms')} мс, источников: "
                f"{len(event.get('sources') or [])}",
                file=sys.stderr,
                flush=True,
            )

    (OUT_DIR / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines: list[str] = [
        "# РУСАЛ-Технолог — отчёт о контрольных запросах",
        "",
        f"Дата прогона: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        "",
        "Ответы получены в работающем приложении (backend + локальная модель "
        "qwen3:4b-instruct-2507-q4_K_M, Ollama). Запрос № 4 выполнялся как продолжение "
        "диалога № 1; запросы № 2, 3 и 5 — в отдельных новых диалогах.",
        "",
        "| № | Время ответа | Источников | Статус |",
        "|---|---|---|---|",
    ]
    for item in results:
        seconds = (item["duration_ms"] or 0) / 1000
        status = "ошибка" if item["error"] else ("≤ 60 с" if seconds <= 60 else "> 60 с")
        lines.append(
            f"| {item['number']} | {seconds:.1f} с | {len(item['sources'])} | {status} |"
        )
    lines.append("")

    for item in results:
        seconds = (item["duration_ms"] or 0) / 1000
        lines += [
            f"## Запрос № {item['number']}",
            "",
            f"**Текст запроса:** «{item['query']}»",
            "",
            f"**Диалог:** `{item['dialog_id']}` ({'продолжение диалога № 1' if item['mode'] == 'continue_1' else 'новый диалог'})",
            "",
            f"**Время полного ответа:** {seconds:.1f} с",
            "",
        ]
        if item["error"]:
            lines += [f"**Ошибка:** {item['error']}", ""]
        lines += ["### Ответ приложения", "", item["content"] or "_ответ не получен_", ""]
        lines += ["### Источники", ""]
        for source in item["sources"]:
            quote = " ".join(source["quote"].split())
            lines += [
                f"{source['ord']}. **{source['doc_title']}, стр. {source['page']}** — "
                f"«{quote}»",
                "",
            ]
        if item.get("log"):
            lines += [
                "### Подтверждение работы приложения (журнал обработки)",
                "",
                "| Время (UTC) | Стадия | Детали |",
                "|---|---|---|",
            ]
            for entry in item["log"]:
                detail = " ".join(str(entry.get("detail", "")).split())[:160]
                lines.append(f"| {entry['ts']} | {entry['stage']} | {detail} |")
            lines.append("")
        lines.append("---")
        lines.append("")

    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Отчёт: {REPORT}")
    failed = [item["number"] for item in results if item["error"]]
    slow = [item["number"] for item in results if (item["duration_ms"] or 999999) > 60000]
    print(f"Ошибки: {failed or 'нет'}, дольше 60 с: {slow or 'нет'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

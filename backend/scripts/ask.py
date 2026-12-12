"""Запрос к работающему приложению из консоли.

    python -m backend.scripts.ask "Нужен сплав для литого кронштейна: предел прочности не менее 320 МПа..."
    python -m backend.scripts.ask --dialog dlg_xxx "Тот же кронштейн, но литьё в песчаные формы..."
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"


def stream(client: httpx.Client, dialog_id: str, text: str, user: str) -> dict:
    payload = {"text": text, "user": user}
    final: dict = {}
    with client.stream("POST", f"{BASE}/api/dialogs/{dialog_id}/messages", json=payload, timeout=180) as response:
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
                    if event["type"] == "stage":
                        print(f"  · {event['message']}", file=sys.stderr)
                    elif event["type"] == "error":
                        print(f"  ! {event['error']}", file=sys.stderr)
                        final["error"] = event["error"]
                    elif event["type"] == "final":
                        final = event
    return final


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("text", nargs="+")
    parser.add_argument("--dialog", default=None)
    parser.add_argument("--user", default="Технолог")
    parser.add_argument("--followup", default=None, help="второй запрос в том же диалоге")
    args = parser.parse_args()
    text = " ".join(args.text)

    with httpx.Client(timeout=180) as client:
        dialog_id = args.dialog
        if not dialog_id:
            created = client.post(f"{BASE}/api/dialogs", json={"user": args.user}).json()
            dialog_id = created["id"]
        if args.followup:
            print("--- первый запрос ---", file=sys.stderr)
            stream(client, dialog_id, text, args.user)
            text = args.followup
        started = time.monotonic()
        result = stream(client, dialog_id, text, args.user)
        elapsed = time.monotonic() - started

    print("=" * 90)
    print(result.get("content") or f"ОШИБКА: {result.get('error')}")
    print("=" * 90)
    print(f"dialog: {dialog_id}")
    print(f"время: {elapsed:.1f} с (сервер: {result.get('duration_ms')} мс)")
    print(f"источников: {len(result.get('sources') or [])}")
    if result.get("unverified_numbers"):
        print("неподтверждённые числа:", result["unverified_numbers"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

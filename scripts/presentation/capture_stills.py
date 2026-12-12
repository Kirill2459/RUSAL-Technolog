"""Статичные скриншоты для слайдов (высокий viewport, без обрезки)."""
from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
IMG = ROOT / "docs" / "img"
BASE = "http://127.0.0.1:8000"

QUERY = (
    "Нужен сплав для литого кронштейна: предел прочности не менее 320 МПа, "
    "важна свариваемость и стойкость к атмосферной коррозии. Что предложишь?"
)


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1150})
        page = context.new_page()
        page.goto(BASE, wait_until="networkidle")

        # Открываем единственный демонстрационный диалог
        page.locator(".dialog-item").first.click()
        page.wait_for_selector(".msg.assistant .source-line", timeout=120_000)
        time.sleep(1.0)
        # прокручиваем к началу ответа, чтобы на слайде был виден вывод
        page.evaluate(
            "() => { const box=document.querySelector('.messages');"
            " const first=document.querySelector('.msg.assistant');"
            " if (box && first) box.scrollTop = first.offsetTop - 12; }"
        )
        time.sleep(0.6)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_answer.png"))

        page.screenshot(
            path=str(IMG / "demo_answer_card.png"),
            clip={"x": 296, "y": 100, "width": 754, "height": 1040},
        )

        # Для PDF и карточки источников открываем второй диалог (кронштейн)
        page.locator(".dialog-item").nth(1).click()
        page.wait_for_selector(".msg.assistant .source-line", timeout=60_000)
        time.sleep(0.8)

        # PDF на нужной странице
        cite = page.locator(".msg.assistant .cite").first
        cite.click()
        page.wait_for_selector(".modal iframe", timeout=30_000)
        time.sleep(1.5)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_pdf.png"))
        page.get_by_role("button", name="Закрыть").first.click()
        time.sleep(0.4)

        page.screenshot(
            path=str(IMG / "demo_sources.png"),
            clip={"x": 1050, "y": 60, "width": 390, "height": 860},
        )

        # Журнал
        page.get_by_role("button", name="Журнал", exact=True).click()
        page.wait_for_selector("table tbody tr", timeout=30_000)
        time.sleep(0.7)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_journal.png"))

        # Оценка
        page.get_by_role("button", name="Диалог", exact=True).click()
        time.sleep(0.8)
        verdict = page.get_by_role("button", name="👍 Подходит")
        if verdict.count():
            verdict.first.click()
            time.sleep(0.8)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_feedback.png"))

        # Ввод нового запроса
        page.get_by_role("button", name="+ Новый диалог").click()
        page.locator(".composer textarea").fill(QUERY)
        time.sleep(0.5)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_input.png"))

        context.close()
        browser.close()
    print("готово:", sorted(path.name for path in IMG.glob("demo_*.png")))


if __name__ == "__main__":
    main()

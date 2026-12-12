"""Скриншоты и видео-демо интерфейса через Playwright (Edge)."""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
IMG = ROOT / "docs" / "img"
RAW = ROOT / "docs" / "video_raw"
BASE = "http://127.0.0.1:8000"

QUERY = (
    "Нужен сплав для литого кронштейна: предел прочности не менее 320 МПа, "
    "важна свариваемость и стойкость к атмосферной коррозии. Что предложишь?"
)


def find_ffmpeg() -> Path | None:
    try:
        import imageio_ffmpeg

        return Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    root = Path.home() / "AppData" / "Local" / "ms-playwright"
    for candidate in root.glob("ffmpeg-*/ffmpeg-win64.exe"):
        return candidate
    return None


def main() -> None:
    IMG.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(RAW, ignore_errors=True)
    RAW.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=False)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(RAW),
            record_video_size={"width": 1280, "height": 720},
            device_scale_factor=1,
        )
        page = context.new_page()
        page.goto(BASE, wait_until="networkidle")

        # 1. Новый диалог и ввод запроса
        page.get_by_role("button", name="+ Новый диалог").click()
        page.locator(".composer textarea").press_sequentially(QUERY, delay=20)
        time.sleep(0.6)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_input.png"))

        # 2. Отправка и стадии обработки
        page.get_by_role("button", name="Отправить запрос").click()
        time.sleep(1.4)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_processing.png"))

        # 3. Ждём полный ответ
        page.wait_for_selector(".msg.assistant .source-line", timeout=180_000)
        time.sleep(2.2)
        last_answer = page.locator(".msg.assistant").last
        last_answer.scroll_into_view_if_needed()
        time.sleep(0.4)
        page.mouse.move(3, 3)
        page.screenshot(path=str(IMG / "demo_answer.png"))
        last_answer.screenshot(path=str(IMG / "demo_answer_full.png"))
        page.evaluate(
            "() => { const box=document.querySelector('.messages'); if (box) box.scrollTop += 420; }"
        )
        time.sleep(1.5)

        # 4. Клик по ссылке источника и панель источников
        cites = page.locator(".msg.assistant .cite")
        if cites.count():
            cites.first.click()
            time.sleep(2.5)
            page.screenshot(path=str(IMG / "demo_pdf.png"))
            close_button = page.get_by_role("button", name="Закрыть")
            if close_button.count():
                close_button.first.click()
                time.sleep(0.4)
        page.locator(".sources-panel").screenshot(path=str(IMG / "demo_sources.png"))

        # 5. Журнал
        page.get_by_role("button", name="Журнал", exact=True).click()
        page.wait_for_selector("table tbody tr", timeout=30_000)
        time.sleep(2.0)
        page.screenshot(path=str(IMG / "demo_journal.png"))

        # 6. Оценка (возвращаемся в диалог)
        page.get_by_role("button", name="Диалог", exact=True).click()
        time.sleep(0.8)
        verdict = page.get_by_role("button", name="👍 Подходит")
        if verdict.count():
            verdict.first.click()
            time.sleep(1.8)
            page.screenshot(path=str(IMG / "demo_feedback.png"))

        context.close()
        video = page.video.path() if page.video else None
        browser.close()

    if video:
        target = ROOT / "docs" / "demo.webm"
        shutil.copy2(video, target)
        print("webm:", target)
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            mp4 = ROOT / "docs" / "demo.mp4"
            subprocess.run(
                [
                    str(ffmpeg), "-y", "-i", str(target),
                    "-vf",
                    "scale=1280:720:force_original_aspect_ratio=decrease,"
                    "pad=1280:720:(ow-iw)/2:(oh-ih)/2",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "23",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(mp4),
                ],
                check=True,
                capture_output=True,
            )
            print("mp4:", mp4, mp4.stat().st_size // 1024, "KB")
    print("screenshots:", sorted(path.name for path in IMG.glob("*.png")))


if __name__ == "__main__":
    main()

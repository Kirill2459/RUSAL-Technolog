"""Сборка PDF-отчёта из docs/report.md (Markdown → HTML → PDF через Edge).

Запуск: python -m backend.scripts.make_report_pdf
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[2]
REPORT_MD = ROOT / "docs" / "report.md"
REPORT_HTML = ROOT / "docs" / "report.html"
REPORT_PDF = ROOT / "docs" / "report.pdf"

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
)

CSS = """
@page { size: A4; margin: 16mm 14mm 16mm 14mm; }
* { box-sizing: border-box; }
body { font-family: Arial, "Segoe UI", sans-serif; font-size: 10.5pt; line-height: 1.45;
       color: #14202e; margin: 0; }
h1 { font-size: 19pt; margin: 0 0 10pt; color: #0b4ea2; }
h2 { font-size: 14pt; margin: 18pt 0 6pt; color: #0b4ea2;
     border-bottom: 1.5pt solid #c9d9ef; padding-bottom: 4pt;
     page-break-after: avoid; }
h3 { font-size: 11.5pt; margin: 12pt 0 4pt; page-break-after: avoid; }
p { margin: 0 0 6pt; text-align: justify; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 10pt; font-size: 9pt; }
th { background: #eef4fc; text-align: left; padding: 4pt 5pt; border: 0.6pt solid #c9d9ef; }
td { padding: 4pt 5pt; border: 0.6pt solid #dbe4f0; vertical-align: top; }
hr { border: 0; border-top: 0.8pt solid #dbe4f0; margin: 10pt 0; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f4f7fb; padding: 0 2pt; }
strong { color: #0d2a4a; }
"""


def main() -> int:
    if not REPORT_MD.exists():
        raise SystemExit("Нет docs/report.md: сначала запустите backend.scripts.eval_queries")

    body = markdown.markdown(
        REPORT_MD.read_text(encoding="utf-8"),
        extensions=["tables", "sane_lists", "nl2br"],
    )
    html = (
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )
    REPORT_HTML.write_text(html, encoding="utf-8")

    edge = next((path for path in EDGE_CANDIDATES if path.exists()), None)
    if edge is None:
        raise SystemExit("Не найден Edge/Chrome для печати PDF")

    if REPORT_PDF.exists():
        REPORT_PDF.unlink()
    result = subprocess.run(
        [
            str(edge),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={REPORT_PDF}",
            REPORT_HTML.as_uri(),
        ],
        capture_output=True,
        timeout=180,
    )
    if not REPORT_PDF.exists():
        print(result.stdout.decode("utf-8", errors="ignore"))
        print(result.stderr.decode("utf-8", errors="ignore"))
        raise SystemExit("PDF не создан")
    print(f"PDF: {REPORT_PDF} ({REPORT_PDF.stat().st_size / 1024:.0f} КБ)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

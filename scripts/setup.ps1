# Установка зависимостей и подготовка индекса (PowerShell)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

Write-Host "1/4 Проверка локальных моделей Ollama…"
$models = & ollama list 2>$null | Out-String
if ($models -notmatch "qwen3:4b-instruct-2507-q4_K_M") {
    Write-Host "   Загружаю qwen3:4b-instruct-2507-q4_K_M (2.5 ГБ)…"
    & ollama pull qwen3:4b-instruct-2507-q4_K_M
}
if ($models -notmatch "bge-m3") {
    Write-Host "   Загружаю bge-m3 (1.2 ГБ)…"
    & ollama pull bge-m3
}

Write-Host "2/4 Python-зависимости…"
python -m pip install -r backend/requirements.txt

Write-Host "3/4 Индексация корпуса…"
python -m backend.scripts.ingest --force
python -m backend.scripts.pages

Write-Host "4/4 Сборка интерфейса…"
Push-Location frontend
npm install
npm run build
Pop-Location

Write-Host ""
Write-Host "Готово. Запуск: scripts/run.ps1  →  http://127.0.0.1:8000"

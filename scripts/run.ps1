# Запуск приложения (backend отдаёт собранный интерфейс)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path "frontend/dist/index.html")) {
    Write-Host "Сборка интерфейса отсутствует, собираю…"
    Push-Location frontend
    npm install
    npm run build
    Pop-Location
}

Write-Host "РУСАЛ-Технолог: http://127.0.0.1:8000"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

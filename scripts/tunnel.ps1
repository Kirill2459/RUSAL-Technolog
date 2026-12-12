# Публикация локального прототипа для экспертов через Cloudflare quick tunnel.
# Модель остаётся локальной: наружу публикуется только HTTP-интерфейс.
#
# Требуется cloudflared: winget install --id Cloudflare.cloudflared
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$backend = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if (-not $backend) {
    Write-Host "Backend не запущен. Сначала выполните scripts/run.ps1 в отдельном окне."
    exit 1
}

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Host "cloudflared не найден. Установите: winget install --id Cloudflare.cloudflared"
    exit 1
}

Write-Host "Публикую http://127.0.0.1:8000 — ссылка появится ниже (действует, пока окно открыто)."
cloudflared tunnel --url http://127.0.0.1:8000

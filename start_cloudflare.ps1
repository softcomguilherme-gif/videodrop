$ErrorActionPreference = "Stop"

$cf = Get-Command cloudflared -ErrorAction SilentlyContinue
$cfExe = if ($cf) { $cf.Source } else {
    @(
        "C:\Program Files (x86)\cloudflared\cloudflared.exe",
        "C:\Program Files\cloudflared\cloudflared.exe",
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\cloudflared.exe")
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not $cfExe) {
    Write-Host ""
    Write-Host "cloudflared nao encontrado no sistema." -ForegroundColor Yellow
    Write-Host "Para instalar via winget, execute:" -ForegroundColor Cyan
    Write-Host "  winget install --id Cloudflare.cloudflared -e" -ForegroundColor White
    Write-Host ""
    exit 1
}

$pythonExe = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Host "Ambiente virtual .venv nao encontrado. Rode 'uv venv .venv' e instale requirements.txt primeiro." -ForegroundColor Red
    exit 1
}

$serverProc = $null
$portOpen = $false
try {
    $portOpen = (Test-NetConnection -ComputerName 127.0.0.1 -Port 8000 -WarningAction SilentlyContinue).TcpTestSucceeded
}
catch {
    $portOpen = $false
}

if (-not $portOpen) {
    Write-Host "Iniciando servidor VideoDrop em http://localhost:8000 ..." -ForegroundColor Cyan
    $serverProc = Start-Process -FilePath $pythonExe -ArgumentList "run.py" -WorkingDirectory $PSScriptRoot -PassThru -NoNewWindow
    Start-Sleep -Seconds 2
}
else {
    Write-Host "Servidor ja esta rodando na porta 8000. Conectando tunel Cloudflare..." -ForegroundColor Green
}

try {
    Write-Host ""
    Write-Host "Abrindo tunel HTTPS via Cloudflare (procure a URL https://*.trycloudflare.com abaixo):" -ForegroundColor Green
    Write-Host "Pressione Ctrl+C para encerrar." -ForegroundColor DarkGray
    Write-Host ""
    & $cfExe tunnel --url http://localhost:8000
}
finally {
    if ($serverProc -and -not $serverProc.HasExited) {
        Write-Host "Encerrando servidor local..." -ForegroundColor Yellow
        Stop-Process -Id $serverProc.Id -Force -ErrorAction SilentlyContinue
    }
}

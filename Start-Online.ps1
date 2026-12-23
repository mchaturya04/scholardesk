$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (Test-Path -LiteralPath '.\config.ps1') { . '.\config.ps1' }
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$tunnelPath = Join-Path $PSScriptRoot 'tools\cloudflared.exe'
if (-not (Test-Path -LiteralPath $pythonPath) -or -not (Test-Path -LiteralPath $tunnelPath)) { throw 'Run Setup.ps1 first.' }
try { $listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue } catch { $listener = $null }
if ($listener) { throw 'Port 8000 is already in use. Stop Start-Local or the existing online demo first.' }
$env:SECURE_COOKIES = 'true'
$env:CLIENT_IP_HEADER = 'cf-connecting-ip'
$env:ANONYMIZED_TELEMETRY = 'false'
$env:LANGSMITH_TRACING = 'false'
New-Item -ItemType Directory -Force -Path runtime | Out-Null
$server = $null
$tunnel = $null
try {
    $server = Start-Process -FilePath $pythonPath -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000','--no-proxy-headers' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput '.\runtime\server.out.log' -RedirectStandardError '.\runtime\server.err.log'
    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($server.HasExited) { throw 'The application failed to start. Read runtime\server.err.log.' }
        try { Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2 | Out-Null; $ready = $true; break }
        catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'The server did not become ready. Read runtime\server.err.log.' }
    $server.Id | Set-Content -LiteralPath '.\runtime\server.pid'
    $tunnel = Start-Process -FilePath $tunnelPath -ArgumentList 'tunnel','--url','http://127.0.0.1:8000','--protocol','http2' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput '.\runtime\tunnel.out.log' -RedirectStandardError '.\runtime\tunnel.err.log'
    $tunnel.Id | Set-Content -LiteralPath '.\runtime\tunnel.pid'
    $publicUrl = $null
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($tunnel.HasExited) { throw 'The tunnel failed. Read runtime\tunnel.err.log.' }
        $logText = Get-Content -LiteralPath '.\runtime\tunnel.err.log' -Raw -ErrorAction SilentlyContinue
        if ($logText -match 'https://[a-z0-9-]+\.trycloudflare\.com') { $publicUrl = $Matches[0]; break }
        Start-Sleep -Seconds 1
    }
    if (-not $publicUrl) { throw 'The tunnel URL was not available. Check runtime\tunnel.err.log and your internet connection.' }
    $publicUrl | Set-Content -LiteralPath '.\runtime\public-url.txt'
    Write-Host "Share this link: $publicUrl" -ForegroundColor Green
    Write-Host 'A new hostname may take a few minutes to become reachable. If it fails immediately, wait and retry.'
    Write-Host 'Leave this window open and keep the computer awake.'
    Write-Host 'Anyone with the link can create an account while registration is open. Ctrl+C ends sharing.'
    Write-Host 'You can also run Stop-Online.ps1 from another PowerShell window.'
    Wait-Process -Id $tunnel.Id
} finally {
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -ErrorAction SilentlyContinue }
    if ($server -and -not $server.HasExited) { & taskkill /PID $server.Id /T /F 2>$null | Out-Null }
}

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (Test-Path -LiteralPath '.\config.ps1') { . '.\config.ps1' }
if (-not (Test-Path -LiteralPath '.\.venv\Scripts\python.exe')) { throw 'Run Setup.ps1 first.' }
$env:SECURE_COOKIES = 'false'
$env:CLIENT_IP_HEADER = ''
$env:ANONYMIZED_TELEMETRY = 'false'
$env:LANGSMITH_TRACING = 'false'
Write-Host 'Open http://127.0.0.1:8000. Leave this window running; Ctrl+C stops the app.' -ForegroundColor Green
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

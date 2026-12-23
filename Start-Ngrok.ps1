$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (Test-Path -LiteralPath '.\config.ps1') { . '.\config.ps1' }
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$ngrokPath = Join-Path $PSScriptRoot 'tools\ngrok.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run Setup.ps1 first.' }
if (-not (Test-Path -LiteralPath $ngrokPath)) { & (Join-Path $PSScriptRoot 'Setup-Ngrok.ps1') }
foreach ($port in @(8000,4040)) {
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($listener) { throw "Port $port is already in use. Stop the existing demo or ngrok instance first." }
}
$env:SECURE_COOKIES = 'true'
$env:CLIENT_IP_HEADER = 'x-forwarded-for'
$env:ANONYMIZED_TELEMETRY = 'false'
$env:LANGSMITH_TRACING = 'false'
New-Item -ItemType Directory -Force -Path runtime | Out-Null
$agentConfig = Join-Path $PSScriptRoot 'runtime\ngrok-agent.yml'
@'
version: "3"
agent:
  web_addr: "127.0.0.1:4040"
'@ | Set-Content -LiteralPath $agentConfig -Encoding utf8
$server = $null
$tunnel = $null
$previousToken = $env:NGROK_AUTHTOKEN
try {
    $server = Start-Process -FilePath $pythonPath -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000','--no-proxy-headers' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput '.\runtime\server.out.log' -RedirectStandardError '.\runtime\server.err.log'
    $server.Id | Set-Content -LiteralPath '.\runtime\server.pid'
    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($server.HasExited) { throw 'The server failed. Read runtime\server.err.log.' }
        try { Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2 | Out-Null; $ready = $true; break }
        catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'The application did not become ready.' }
    if (-not $previousToken) {
        Write-Host 'Get your authtoken from https://dashboard.ngrok.com/get-started/your-authtoken'
        $secureToken = Read-Host 'Paste your ngrok authtoken here (hidden; not saved to disk)' -AsSecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
        try { $env:NGROK_AUTHTOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer); $secureToken.Dispose() }
        if (-not $env:NGROK_AUTHTOKEN) { throw 'A tunnel authtoken is required.' }
    }
    $tunnel = Start-Process -FilePath $ngrokPath -ArgumentList 'http','http://127.0.0.1:8000','--config',('"' + $agentConfig + '"'),'--log','stdout','--log-format','json','--inspect=false' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput '.\runtime\ngrok.out.log' -RedirectStandardError '.\runtime\ngrok.err.log'
    $env:NGROK_AUTHTOKEN = $previousToken
    $tunnel.Id | Set-Content -LiteralPath '.\runtime\tunnel.pid'
    $publicUrl = $null
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($tunnel.HasExited) { throw 'ngrok failed. Read runtime\ngrok.err.log and verify the token and free-plan limits.' }
        try {
            $endpoints = Invoke-RestMethod -Uri 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 2
            $publicUrl = ($endpoints.tunnels | Where-Object { $_.public_url -like 'https://*' } | Select-Object -First 1).public_url
            if ($publicUrl) { break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $publicUrl) { throw 'No HTTPS endpoint became available. Inspect runtime\ngrok.err.log.' }
    $publicUrl | Set-Content -LiteralPath '.\runtime\public-url.txt'
    Write-Host "Share this link: $publicUrl" -ForegroundColor Green
    Write-Host 'Leave this window open and keep the computer awake. Ctrl+C or Stop-Online.ps1 stops sharing.'
    Write-Host 'The free plan may show visitors a provider warning page and has usage quotas.'
    Wait-Process -Id $tunnel.Id
} finally {
    $env:NGROK_AUTHTOKEN = $previousToken
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -ErrorAction SilentlyContinue }
    if ($server -and -not $server.HasExited) { & taskkill /PID $server.Id /T /F 2>$null | Out-Null }
}

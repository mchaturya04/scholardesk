$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
foreach ($serviceName in @('tunnel', 'server')) {
    $pidPath = Join-Path $PSScriptRoot "runtime\$serviceName.pid"
    if (-not (Test-Path -LiteralPath $pidPath)) { continue }
    $serviceId = [int](Get-Content -LiteralPath $pidPath -Raw)
    $serviceProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$serviceId" -ErrorAction SilentlyContinue
    if (-not $serviceProcess) { continue }
    $expectedPaths = if ($serviceName -eq 'tunnel') { @((Join-Path $PSScriptRoot 'tools\cloudflared.exe'),(Join-Path $PSScriptRoot 'tools\ngrok.exe')) } else { @((Join-Path $PSScriptRoot '.venv\Scripts\python.exe')) }
    $belongsToDemo = $false
    foreach ($expectedPath in $expectedPaths) { if ($serviceProcess.CommandLine -like "*$expectedPath*") { $belongsToDemo = $true } }
    if (-not $belongsToDemo) { Write-Warning "Skipped reused process ID $serviceId."; continue }
    & taskkill /PID $serviceId /T /F 2>$null | Out-Null
}
Write-Host 'Stopped the demo server and public tunnel. Your saved documents and chats remain.' -ForegroundColor Green

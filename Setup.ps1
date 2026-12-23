param([string]$PythonExe = '', [switch]$SkipModels)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (Test-Path -LiteralPath '.\config.ps1') { . '.\config.ps1' }
if (-not $PythonExe) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $PythonExe = (& py -3.12 -c 'import sys; print(sys.executable)')
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 (64-bit) from python.org, then run Setup again.' }
    } elseif (Get-Command python -ErrorAction SilentlyContinue) { $PythonExe = (Get-Command python).Source }
    else { throw 'Install Python 3.12 (64-bit) from python.org first.' }
}
& $PythonExe -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 is required for this tested dependency set"'
if ($LASTEXITCODE -ne 0) { throw 'Use Python 3.12 (64-bit).' }
if (-not (Test-Path -LiteralPath '.\.venv\Scripts\python.exe')) {
    & $PythonExe -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the internet connection.' }
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) { throw 'Install Ollama from https://ollama.com/download/windows, reopen PowerShell, and rerun Setup.' }
if (-not $SkipModels) {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3 | Out-Null }
    catch {
        Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden
        Start-Sleep -Seconds 4
    }
    $chatModel = if ($env:CHAT_MODEL) { $env:CHAT_MODEL } else { 'llama3.2:3b' }
    $embeddingModel = if ($env:EMBED_MODEL) { $env:EMBED_MODEL } else { 'nomic-embed-text' }
    & $ollama.Source pull $chatModel
    if ($LASTEXITCODE -ne 0) { throw 'Chat model download failed.' }
    & $ollama.Source pull $embeddingModel
    if ($LASTEXITCODE -ne 0) { throw 'Embedding model download failed.' }
}
New-Item -ItemType Directory -Force -Path tools | Out-Null
if (-not (Test-Path -LiteralPath '.\tools\cloudflared.exe')) {
    Write-Host 'Downloading the official Cloudflare Tunnel connector...'
    Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile '.\tools\cloudflared.exe'
}
Write-Host 'Setup complete. Run .\Start-Local.ps1 to preview, or .\Start-Online.ps1 to share.' -ForegroundColor Green

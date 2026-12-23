$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
New-Item -ItemType Directory -Force -Path tools,runtime | Out-Null
if (-not (Test-Path -LiteralPath '.\tools\ngrok.exe')) {
    $zipPath = Join-Path $PSScriptRoot 'runtime\ngrok-download.zip'
    Invoke-WebRequest -Uri 'https://bin.ngrok.com/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip' -OutFile $zipPath
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $entry = $archive.GetEntry('ngrok.exe')
        if (-not $entry) { throw 'The official download did not contain ngrok.exe.' }
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $PSScriptRoot 'tools\ngrok.exe'), $true)
    } finally { $archive.Dispose() }
}
& '.\tools\ngrok.exe' version
Write-Host 'Sign in at https://dashboard.ngrok.com and obtain your tunnel authtoken. Do not paste it into chat.'
Write-Host 'Run Start-Ngrok.ps1 and enter the token into its hidden local prompt.' -ForegroundColor Green

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$databasePath = Join-Path $projectRoot '.local-dev\kaanix-restaurant-v4-dev.db'

if (-not (Test-Path -LiteralPath $venvPython)) {
    throw 'Local environment is missing. Run .\scripts\setup-local.ps1 first.'
}
if (-not (Test-Path -LiteralPath $databasePath)) {
    throw 'Local database is missing. Run .\scripts\setup-local.ps1 first.'
}

$databaseUrlPath = $databasePath.Replace('\', '/')
$env:KAANIX_CLOUD_DATABASE_URL = "sqlite:///$databaseUrlPath"
$env:KAANIX_ENV = 'development'
$secretBytes = New-Object byte[] 48
$random = [Security.Cryptography.RandomNumberGenerator]::Create()
try { $random.GetBytes($secretBytes) } finally { $random.Dispose() }
$env:KAANIX_WEB_SESSION_SECRET = [Convert]::ToBase64String($secretBytes)

Push-Location $projectRoot
try {
    Write-Host 'KAANIX Restaurant Online V4: http://127.0.0.1:5058/login' -ForegroundColor Green
    Write-Host 'Press Ctrl+C to stop.'
    & $venvPython -m flask --app 'app:create_app' run --host 127.0.0.1 --port 5058 --no-debugger --no-reload
}
finally {
    Pop-Location
}


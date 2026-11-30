[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$AdminPassword,
    [string]$PythonExecutable = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$dataDirectory = Join-Path $projectRoot '.local-dev'
$databasePath = Join-Path $dataDirectory 'kaanix-restaurant-v4-dev.db'

if (-not (Test-Path -LiteralPath $venvPython)) {
    if ($PythonExecutable) {
        if (-not (Test-Path -LiteralPath $PythonExecutable)) { throw "Python executable not found: $PythonExecutable" }
        $pythonCommand = $PythonExecutable
        $pythonArguments = @()
    }
    else {
        $selector = @('-3.13', '-3.12', '-3.11') | Where-Object {
            & py $_ -c 'import sys' 2>$null
            $LASTEXITCODE -eq 0
        } | Select-Object -First 1
        if (-not $selector) { throw 'Install 64-bit Python 3.11, 3.12, or 3.13, then rerun setup.' }
        $pythonCommand = 'py'
        $pythonArguments = @($selector)
    }
    $versionText = & $pythonCommand @pythonArguments -c 'import sys; print(str(sys.version_info.major)+chr(46)+str(sys.version_info.minor))'
    $version = [version]$versionText
    if ($version -lt [version]'3.11' -or $version -ge [version]'3.14') {
        throw 'This approved V4 dependency set requires Python 3.11, 3.12, or 3.13.'
    }
    & $pythonCommand @pythonArguments -m venv (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Unable to create the local virtual environment.' }
}

& $venvPython -m pip install --disable-pip-version-check -r (Join-Path $projectRoot 'requirements.txt')
New-Item -ItemType Directory -Path $dataDirectory -Force | Out-Null

$databaseUrlPath = $databasePath.Replace('\', '/')
$env:KAANIX_CLOUD_DATABASE_URL = "sqlite:///$databaseUrlPath"
$env:KAANIX_ENV = 'development'
$env:KAANIX_BOOTSTRAP_COMPANY_GLOBAL_ID = '41ac186f-7ee7-4b26-982b-1bb305114f58'
$env:KAANIX_COMPANY_NAME = 'KAANIX Restaurant V4 Development'
$env:KAANIX_BOOTSTRAP_ADMIN_USERNAME = 'developer.owner'
$env:KAANIX_BOOTSTRAP_ADMIN_EMAIL = 'developer.owner@local.test'
$env:KAANIX_BOOTSTRAP_ADMIN_DISPLAY_NAME = 'Developer Owner'
$env:KAANIX_BOOTSTRAP_ADMIN_PASSWORD = $AdminPassword
$env:KAANIX_BRANCH_NAME = 'Local Development Branch'
$env:KAANIX_BRANCH_CODE = 'DEV'

Push-Location $projectRoot
try {
    & $venvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
    & $venvPython -m flask --app 'app:create_app' bootstrap-admin
    if ($LASTEXITCODE -ne 0) { throw 'Administrator bootstrap failed.' }
}
finally {
    Pop-Location
    Remove-Item Env:KAANIX_BOOTSTRAP_ADMIN_PASSWORD -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host 'Local setup complete.' -ForegroundColor Green
Write-Host 'Login: developer.owner@local.test (or developer.owner)'
Write-Host 'Start: .\scripts\start-local.ps1'


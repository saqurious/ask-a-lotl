<#
.SYNOPSIS
  Installs the Ask-a-Lotl project dependencies.
.DESCRIPTION
  Python packages are managed with uv (project in api\). Web packages use npm (web\).
  Safe to run again: after the first run it installs from the lock files.
.PARAMETER Root
  Repository root. Default: the parent of this script's folder.
.PARAMETER SkipWeb
  Install the Python dependencies only.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\install-deps.ps1
#>
[CmdletBinding()]
param(
    [string]$Root,
    [switch]$SkipWeb
)

$ErrorActionPreference = 'Stop'
$PythonVersion = '3.12'

if (-not $Root) { $Root = Split-Path $PSScriptRoot -Parent }
$Root = (Resolve-Path -LiteralPath $Root).Path
$api = Join-Path $Root 'api'
$web = Join-Path $Root 'web'
if (-not (Test-Path -LiteralPath $api)) {
    throw "No 'api' folder in $Root. Run create-structure.ps1 first, or pass -Root."
}
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Test-Command([string]$Name) { [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    Write-Host "> $Exe $($Arguments -join ' ')" -ForegroundColor Cyan
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed with exit code $LASTEXITCODE." }
}

# ---- uv ----
if (-not (Test-Command uv)) {
    if (-not (Test-Command winget)) {
        throw 'uv is not installed. Install it from https://docs.astral.sh/uv/ and run this script again.'
    }
    Invoke-Checked winget @('install', '--id=astral-sh.uv', '-e')
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not (Test-Command uv)) { throw 'uv was installed. Open a new terminal and run this script again.' }
}

# ---- Python ----
Push-Location $api
try {
    $pyproject = Join-Path $api 'pyproject.toml'
    $hasProject = (Test-Path -LiteralPath $pyproject) -and
                  [bool](Select-String -LiteralPath $pyproject -Pattern '^\[project\]' -Quiet)
    if (-not $hasProject) {
        $content = @"
[project]
name = "ask-a-lotl-api"
version = "0.1.0"
requires-python = ">=$PythonVersion"
dependencies = []

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
"@
        [System.IO.File]::WriteAllText($pyproject, "$content`n", $utf8)
    }
    $versionFile = Join-Path $api '.python-version'
    if (-not (Test-Path -LiteralPath $versionFile)) {
        [System.IO.File]::WriteAllText($versionFile, "$PythonVersion`n", $utf8)
    }

    if (Test-Path -LiteralPath (Join-Path $api 'uv.lock')) {
        Invoke-Checked uv @('sync', '--all-groups', '--locked')
    }
    else {
        $runtime = @(
            'fastapi', 'uvicorn[standard]', 'pydantic-settings', 'httpx', 'openai',
            'sqlalchemy[asyncio]', 'asyncpg', 'alembic', 'pyjwt[crypto]',
            'igraph', 'numpy', 'markdown-it-py', 'python-docx', 'fpdf2',
            'azure-identity', 'azure-storage-blob', 'azure-monitor-opentelemetry'
        )
        Invoke-Checked uv (@('add') + $runtime)
        Invoke-Checked uv @('add', '--dev', 'pytest', 'pytest-asyncio', 'respx', 'ruff', 'mypy')
        Invoke-Checked uv @('add', '--group', 'eval', 'pyyaml')
        Invoke-Checked uv @('sync', '--all-groups')
    }
}
finally { Pop-Location }

# ---- Web ----
if (-not $SkipWeb) {
    $npm = if ($env:OS -eq 'Windows_NT') { 'npm.cmd' } else { 'npm' }
    if (-not (Test-Command $npm)) {
        Write-Warning 'Node.js (npm) not found, so web packages were skipped. Install Node.js LTS and run again.'
    }
    else {
        Push-Location $web
        try {
            if (Test-Path -LiteralPath (Join-Path $web 'package-lock.json')) {
                Invoke-Checked $npm @('ci')
            }
            else {
                Invoke-Checked $npm @('pkg', 'set', 'name=ask-a-lotl-web', 'type=module',
                    'scripts.dev=vite', 'scripts.build=vite build', 'scripts.test=vitest run')
                Invoke-Checked $npm @('install', 'react', 'react-dom', '@xyflow/react',
                    '@azure/msal-browser', '@azure/msal-react', '@microsoft/applicationinsights-web')
                Invoke-Checked $npm @('install', '--save-dev', 'vite', '@vitejs/plugin-react', 'typescript',
                    '@types/react', '@types/react-dom', 'vitest', '@testing-library/react',
                    '@testing-library/dom', 'jsdom')
            }
        }
        finally { Pop-Location }
    }
}

Write-Host "`nDependencies installed." -ForegroundColor Green
Write-Host 'Commit api\pyproject.toml, api\uv.lock, api\.python-version and the web package files.'
Write-Host 'Check your LLM endpoint:  uv run --project api python eval\latency\check_llm.py --model <name>'

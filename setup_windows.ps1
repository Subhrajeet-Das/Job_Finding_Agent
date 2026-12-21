$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

Write-Host 'US Tech Job Finder & Application Agent - Windows setup' -ForegroundColor Cyan

$pythonCommand = $null
$pythonArgs = @()

$pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if ($pyLauncher) {
    try {
        & $pyLauncher.Source -3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)' 2>$null
        if ($LASTEXITCODE -eq 0) {
            $pythonCommand = $pyLauncher.Source
            $pythonArgs = @('-3')
        }
    } catch { }
}

if (-not $pythonCommand) {
    $pythonOnPath = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonOnPath) {
        try {
            & $pythonOnPath.Source -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $pythonCommand = $pythonOnPath.Source }
        } catch { }
    }
}

if (-not $pythonCommand) {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.13-64\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.12-64\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python314\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
    )
    $pythonCommand = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not $pythonCommand) {
    throw 'Python 3.11+ was not found. Install it from https://www.python.org/downloads/windows/ and rerun setup.'
}

Write-Host "Using Python: $pythonCommand $($pythonArgs -join ' ')"
& $pythonCommand @pythonArgs --version
if ($LASTEXITCODE -ne 0) { throw 'Python could not be started.' }

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path $venvPython) {
    & $venvPython --version *> $null
    if ($LASTEXITCODE -ne 0) {
        $backup = ".venv_broken_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
        Rename-Item '.venv' $backup
        Write-Warning "Previous broken virtual environment was preserved as $backup"
    }
}

if (-not (Test-Path $venvPython)) {
    & $pythonCommand @pythonArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}

& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }

$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path $envFile)) { Copy-Item '.env.example' '.env' }

# Upgrade only the employment-type line. The tested helper preserves all other
# local .env entries, including Gmail and Gemini credentials.
& $venvPython -c "from modules.env_loader import migrate_employment_types_setting; changed = migrate_employment_types_setting(); print('Updated ACCEPTED_EMPLOYMENT_TYPES to C2C, W2, Full-time and Contract; other .env settings preserved.' if changed else 'Employment-type configuration already up to date.')"
if ($LASTEXITCODE -ne 0) { throw 'Employment-type configuration migration failed.' }

Write-Host ''
Write-Host 'Setup completed successfully.' -ForegroundColor Green
Write-Host 'Run: .\run_project.bat'
Write-Host 'Option 2 searches public job-board APIs automatically; no LinkedIn scraping is used.'
Write-Host 'Tests: & .\.venv\Scripts\python.exe -m unittest discover -s tests -v'

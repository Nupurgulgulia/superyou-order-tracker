# One command to set up and run the tracker on http://127.0.0.1:8000
#   .\run.ps1              set up if needed, load synthetic data if none, start
#   .\run.ps1 -Reload      regenerate and reload the synthetic dataset first
#   .\run.ps1 -Test        backend tests, reconcile, risk replay, accuracy, LLM dry run, frontend tests
param([switch]$Reload, [switch]$Test, [int]$Port = 8000)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

# Virtualenv lives at a short path: deep project folders hit the Windows
# 260-character path limit when pip installs pandas/pytz. Override with SUPERYOU_VENV.
$venv = if ($env:SUPERYOU_VENV) { $env:SUPERYOU_VENV } else { Join-Path $env:USERPROFILE ".venvs\superyou-tracker" }
$py = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $py)) {
    $base = (Get-Command python -ErrorAction SilentlyContinue).Source
    $local = Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"
    if (Test-Path $local) { $base = $local }
    if (-not $base) { throw "Python 3.11 not found. Install it (winget install Python.Python.3.11) and rerun." }
    Write-Host "Creating virtualenv at $venv"
    & $base -m venv $venv
    & $py -m pip install -q -r (Join-Path $root "backend\requirements.txt")
}

Push-Location (Join-Path $root "backend")
try {
    if ($Test) {
        & $py -m pytest -q
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $py scripts\reconcile.py
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $py scripts\replay_risk.py
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $py scripts\accuracy.py
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $py scripts\tag.py --tagger llm --dry-run | Select-Object -First 3
        Push-Location (Join-Path $root "frontend")
        if (-not (Test-Path "node_modules")) { npm install --no-audit --no-fund }
        npm test
        $code = $LASTEXITCODE
        Pop-Location
        exit $code
    }
    if ($Reload -or -not (Test-Path (Join-Path $root "data\tracker.db"))) {
        & $py scripts\load.py --synthetic
    }
    if (-not (Test-Path (Join-Path $root "frontend\dist\index.html"))) {
        Push-Location (Join-Path $root "frontend")
        npm install --no-audit --no-fund
        npm run build
        Pop-Location
    }
    Write-Host "Tracker running at http://127.0.0.1:$Port  (Ctrl+C to stop)"
    & $py -m uvicorn app.api:app --host 127.0.0.1 --port $Port
} finally {
    Pop-Location
}

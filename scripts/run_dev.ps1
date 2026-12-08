# Development server with auto-reload. Run from the project root: .\scripts\run_dev.ps1
$ErrorActionPreference = "Stop"
if (-not (Test-Path .\venv\Scripts\Activate.ps1)) { throw "Create the virtualenv first: python -m venv venv" }
. .\venv\Scripts\Activate.ps1
$env:APP_ENV = "development"

# The delivery archive excludes node_modules and the old compiled bundle.
if (-not (Test-Path .\frontend\dist\index.html)) {
    Push-Location .\frontend
    try {
        npm install
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    } finally { Pop-Location }
}
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

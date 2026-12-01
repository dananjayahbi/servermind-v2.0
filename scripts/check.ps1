# Full local quality gate.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Python: ruff" -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m ruff check backend
if ($LASTEXITCODE -ne 0) { throw "ruff failed" }

Write-Host "Python: pytest" -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "pytest failed" }

Push-Location "$Root\frontend"
Write-Host "Frontend: lint" -ForegroundColor Cyan
npm run lint
if ($LASTEXITCODE -ne 0) { throw "eslint failed" }

Write-Host "Frontend: typecheck" -ForegroundColor Cyan
npm run typecheck
if ($LASTEXITCODE -ne 0) { throw "typecheck failed" }

Write-Host "Frontend: production build" -ForegroundColor Cyan
npm run build
if ($LASTEXITCODE -ne 0) { throw "next build failed" }
Pop-Location

Write-Host ""
Write-Host "All checks passed." -ForegroundColor Green

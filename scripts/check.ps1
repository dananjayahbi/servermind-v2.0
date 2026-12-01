# Full local quality gate.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Python: ruff" -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m ruff check backend sdk\python scripts integrations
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

Write-Host "Desktop: feature checks" -ForegroundColor Cyan
node "$Root\desktop\electron\features.test.cjs"
if ($LASTEXITCODE -ne 0) { throw "desktop feature checks failed" }

Write-Host "TypeScript SDK: typecheck" -ForegroundColor Cyan
& "$Root\frontend\node_modules\.bin\tsc.cmd" -p "$Root\sdk\typescript\tsconfig.json" --noEmit
if ($LASTEXITCODE -ne 0) { throw "typescript sdk typecheck failed" }

Write-Host ""
Write-Host "All checks passed." -ForegroundColor Green

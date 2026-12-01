# Development launcher. Starts the backend on 47831 and the console on 47832.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path "$Root\.venv\Scripts\servermind.exe")) {
    throw "Python environment not found. Run: python -m venv .venv; .\.venv\Scripts\pip install -e '.[dev]'"
}
if (-not (Test-Path "$Root\frontend\node_modules")) {
    throw "Frontend dependencies not found. Run: cd frontend; npm install"
}

$env:SERVERMIND_HOME = "$Root\.servermind-dev"

Write-Host "Starting ServerMind backend on http://127.0.0.1:47831" -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "cd '$Root'; `$env:SERVERMIND_HOME='$Root\.servermind-dev'; .\.venv\Scripts\servermind.exe serve --port 47831"
)

Start-Sleep -Seconds 1

Write-Host "Starting console on http://localhost:47832" -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "cd '$Root\frontend'; npm run dev"
)

Write-Host ""
Write-Host "Console: http://localhost:47832" -ForegroundColor Green
Write-Host "API:     http://127.0.0.1:47831/api/v1/health" -ForegroundColor Green
Write-Host "MCP:     http://127.0.0.1:47831/mcp" -ForegroundColor Green

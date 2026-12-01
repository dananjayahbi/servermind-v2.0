# Build the static console, the backend sidecar, and the Electron installer.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "1/4 Building static console..." -ForegroundColor Cyan
Push-Location "$Root\frontend"
npm ci
if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
npm run build:desktop
if ($LASTEXITCODE -ne 0) { throw "Frontend export failed" }
Pop-Location

Write-Host "2/4 Packaging Python backend..." -ForegroundColor Cyan
& "$PSScriptRoot\package-backend.ps1"

Write-Host "3/4 Installing desktop dependencies..." -ForegroundColor Cyan
Push-Location "$Root\desktop"
npm ci
if ($LASTEXITCODE -ne 0) { throw "Desktop npm ci failed" }
Pop-Location

Write-Host "4/4 Building Electron installer..." -ForegroundColor Cyan
Push-Location "$Root\desktop"
npm run dist
if ($LASTEXITCODE -ne 0) { throw "Electron builder failed" }
Pop-Location

Write-Host ""
Write-Host "Release artifacts: $Root\desktop\release" -ForegroundColor Green

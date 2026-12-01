# Build the frozen Python sidecar in one-folder mode.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Python environment not found at $Python"
}

& $Python -m pip install "pyinstaller>=6.6,<7.0"
if ($LASTEXITCODE -ne 0) { throw "Could not install PyInstaller" }

$Dist = "$Root\backend\dist"
$Build = "$Root\backend\build"
if (Test-Path $Dist) { Remove-Item $Dist -Recurse -Force }
if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --name servermind-backend `
    --paths "$Root\backend" `
    --distpath $Dist `
    --workpath $Build `
    --specpath $Build `
    --collect-all mcp `
    --collect-all paramiko `
    --collect-all sqlalchemy `
    --collect-all uvicorn `
    --hidden-import mcp.server.fastmcp `
    --hidden-import uvicorn.logging `
    --hidden-import uvicorn.loops.auto `
    --hidden-import uvicorn.protocols.http.auto `
    --hidden-import uvicorn.protocols.websockets.auto `
    --hidden-import uvicorn.lifespan.on `
    "$Root\scripts\backend_entry.py"

if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host ""
Write-Host "Backend sidecar: $Dist\servermind-backend\servermind-backend.exe" -ForegroundColor Green

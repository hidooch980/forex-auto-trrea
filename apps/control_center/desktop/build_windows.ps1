$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = (Resolve-Path ..\..).Path
$AppRoot = Split-Path -Parent $PSScriptRoot
Set-Location $AppRoot

python --version
if ($LASTEXITCODE -ne 0) { throw "Python is required." }

python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }

python -m pip install -r .\desktop\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Desktop dependency installation failed." }

if (Test-Path .\build) { Remove-Item .\build -Recurse -Force }
if (Test-Path .\dist) { Remove-Item .\dist -Recurse -Force }
if (Test-Path .\Meta_MGX_5.spec) { Remove-Item .\Meta_MGX_5.spec -Force }

python -m PyInstaller --noconfirm --clean --onefile --windowed --name Meta_MGX_5 --paths . --paths $RepoRoot --collect-submodules backend --collect-submodules mgx --collect-all uvicorn --collect-all webview --collect-all pandas --add-data "data;data" --add-data ".\desktop\version.json;." .\desktop\app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$Exe = Join-Path $AppRoot "dist\Meta_MGX_5.exe"
if (-not (Test-Path $Exe)) { throw "Expected EXE was not created." }

$Hash = (Get-FileHash $Exe -Algorithm SHA256).Hash
"SHA256  $Hash  Meta_MGX_5.exe" | Set-Content (Join-Path $AppRoot "dist\SHA256SUMS.txt") -Encoding ASCII
Write-Host "Built unsigned engineering artifact: $Exe"
Write-Host "SHA256: $Hash"

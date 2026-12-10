$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$AppRoot = Split-Path -Parent $PSScriptRoot
Set-Location $AppRoot

$VersionFile = Join-Path $PSScriptRoot "version.json"
if (-not (Test-Path $VersionFile)) { throw "Desktop version metadata is missing." }
$VersionInfo = Get-Content $VersionFile -Raw | ConvertFrom-Json
$ContractRegistry = Get-Content (Join-Path $RepoRoot "mgx\contracts\registry.json") -Raw | ConvertFrom-Json
if ($VersionInfo.contract_version -ne $ContractRegistry.contract_version) { throw "Desktop contract version does not match shared MGX registry." }
if ($VersionInfo.product -ne "Meta_MGX_5") { throw "Unexpected desktop product identity." }
if ($VersionInfo.version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw "Invalid desktop semantic version." }
if ([string]::IsNullOrWhiteSpace($VersionInfo.contract_version)) { throw "MGX contract version is missing." }
$UpdatePublicKey = $env:MGX_DESKTOP_UPDATE_PUBLIC_KEY_B64
if (-not [string]::IsNullOrWhiteSpace($UpdatePublicKey)) {
    $VersionInfo.update_public_key_b64 = $UpdatePublicKey
}
$BundledVersionPath = Join-Path $env:TEMP "mgx-desktop-version-$env:GITHUB_RUN_ID.json"
$VersionInfo | ConvertTo-Json -Depth 8 | Set-Content $BundledVersionPath -Encoding UTF8
Write-Host "Building $($VersionInfo.product) version $($VersionInfo.version), MGX contract $($VersionInfo.contract_version)"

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

$SourceCommit = git -C $RepoRoot rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw "Unable to determine source commit." }
$BuildInfo = @(
    "product=$($VersionInfo.product)"
    "version=$($VersionInfo.version)"
    "channel=$($VersionInfo.channel)"
    "contract_version=$($VersionInfo.contract_version)"
    "source_commit=$SourceCommit"
    "workflow_run_id=$env:GITHUB_RUN_ID"
)
$BuildInfoPath = Join-Path $AppRoot "dist\BUILD_INFO.txt"
$BuildInfo | Set-Content $BuildInfoPath -Encoding UTF8

$ExeHash = (Get-FileHash $Exe -Algorithm SHA256).Hash
$InfoHash = (Get-FileHash $BuildInfoPath -Algorithm SHA256).Hash
@(
    "SHA256  $ExeHash  Meta_MGX_5.exe"
    "SHA256  $InfoHash  BUILD_INFO.txt"
) | Set-Content (Join-Path $AppRoot "dist\SHA256SUMS.txt") -Encoding ASCII

Write-Host "Built unsigned engineering artifact: $Exe"
Write-Host "SHA256: $ExeHash"

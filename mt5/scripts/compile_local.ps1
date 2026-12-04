[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$MetaEditorPath,
    [string]$SourcePath = (Join-Path $PSScriptRoot "..\Experts\MGX_Risk_Manager.mq5"),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "..\..\dist")
)

$ErrorActionPreference = "Stop"
$editor = (Resolve-Path -LiteralPath $MetaEditorPath).Path
$source = (Resolve-Path -LiteralPath $SourcePath).Path
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$outputDir = (Resolve-Path -LiteralPath $OutputDirectory).Path

$logPath = Join-Path $outputDir "MGX_MetaEditor_Compile.log"
$compiledPath = [System.IO.Path]::ChangeExtension($source, ".ex5")
if (Test-Path -LiteralPath $compiledPath) { Remove-Item -LiteralPath $compiledPath -Force }
if (Test-Path -LiteralPath $logPath) { Remove-Item -LiteralPath $logPath -Force }

$arguments = @('/compile:"' + $source + '"', '/log:"' + $logPath + '"')
$process = Start-Process -FilePath $editor -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden

if (-not (Test-Path -LiteralPath $logPath)) {
    throw "MetaEditor did not produce a compile log. Process exit code: $($process.ExitCode)"
}
$logText = Get-Content -LiteralPath $logPath -Raw
if ($logText -notmatch '(?i)0\s+errors?') {
    throw "Compile log does not confirm zero errors. Review: $logPath"
}
if (-not (Test-Path -LiteralPath $compiledPath)) {
    throw "MetaEditor log reports no errors but the expected EX5 file was not created."
}

$destination = Join-Path $outputDir "MGX_Risk_Manager.ex5"
Copy-Item -LiteralPath $compiledPath -Destination $destination -Force
$hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
$manifest = @(
    "source=$source"
    "metaeditor=$editor"
    "process_exit_code=$($process.ExitCode)"
    "compiled_at_utc=$([DateTime]::UtcNow.ToString('o'))"
    "ex5_sha256=$hash"
    "compile_log=$logPath"
)
$manifestPath = Join-Path $outputDir "MGX_Risk_Manager_BUILD_MANIFEST.txt"
$manifest | Set-Content -LiteralPath $manifestPath -Encoding UTF8

Write-Host "EX5 compile output: $destination"
Write-Host "SHA256: $hash"
Write-Host "Manifest: $manifestPath"
Write-Host "Review compiler warnings in: $logPath"

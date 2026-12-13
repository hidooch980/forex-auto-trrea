[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$MetaEditorPath,
    [string[]]$SourcePaths = @(),
    [string]$OutputDirectory = ""
)

$ErrorActionPreference = "Stop"

# $PSScriptRoot is empty inside param() defaults under Windows PowerShell
# (powershell -File), so every path default is resolved here in the body.
$scriptDir = $PSScriptRoot
if ([string]::IsNullOrEmpty($scriptDir)) {
    $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
}
if ($SourcePaths.Count -eq 0) {
    $SourcePaths = @(
        (Join-Path $scriptDir "..\Experts\MGX_Risk_Manager.mq5"),
        (Join-Path $scriptDir "..\Experts\MGX_TITAN_FX_Collector.mq5"),
        (Join-Path $scriptDir "..\Scripts\MGX_Initialize_Risk_State.mq5"),
        (Join-Path $scriptDir "..\Scripts\MGX_Reset_Drawdown_Lock.mq5")
    )
}
if ([string]::IsNullOrEmpty($OutputDirectory)) {
    $OutputDirectory = Join-Path $scriptDir "..\..\dist"
}
$editor = (Resolve-Path -LiteralPath $MetaEditorPath).Path
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$outputDir = (Resolve-Path -LiteralPath $OutputDirectory).Path
$buildId = [DateTime]::UtcNow.ToString("yyyyMMddTHHmmssfffZ")
$stagingDir = Join-Path $outputDir (".mgx-staging-" + $buildId)
New-Item -ItemType Directory -Path $stagingDir | Out-Null

try {
    foreach ($sourcePath in $SourcePaths) {
        $source = (Resolve-Path -LiteralPath $sourcePath).Path
        $baseName = [System.IO.Path]::GetFileNameWithoutExtension($source)
        $stagedSource = Join-Path $stagingDir ([System.IO.Path]::GetFileName($source))
        $logPath = Join-Path $outputDir ($baseName + "_" + $buildId + "_MetaEditor_Compile.log")
        $compiledPath = [System.IO.Path]::ChangeExtension($stagedSource, ".ex5")
        $destination = Join-Path $outputDir ($baseName + "_" + $buildId + ".ex5")
        $manifestPath = Join-Path $outputDir ($baseName + "_" + $buildId + "_BUILD_MANIFEST.txt")

        # Compile a staging copy. Never delete or overwrite an EX5 beside the
        # repository source, and give every build uniquely named output files.
        Copy-Item -LiteralPath $source -Destination $stagedSource
        if ($baseName -eq "MGX_Risk_Manager") {
            $lifecycleInclude = Join-Path $scriptDir "..\\Include\\MGX_Order_Lifecycle.mqh"
            $resolvedInclude = (Resolve-Path -LiteralPath $lifecycleInclude).Path
            Copy-Item -LiteralPath $resolvedInclude -Destination (Join-Path $stagingDir "MGX_Order_Lifecycle.mqh")
        }
        $arguments = @('/compile:"' + $stagedSource + '"', '/log:"' + $logPath + '"')
        $process = Start-Process -FilePath $editor -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden

        # MetaEditor 5.0.0.6410 returns exit code 1 for a clean "0 errors" build.
        # Accept exit code 0 or 1 ONLY together with a log that reports exactly
        # zero errors and a non-empty EX5; every other outcome fails hard.
        $metaEditorExitCode = $process.ExitCode
        if ($metaEditorExitCode -ne 0 -and $metaEditorExitCode -ne 1) {
            throw "MetaEditor returned unexpected exit code $metaEditorExitCode for $baseName."
        }
        if (-not (Test-Path -LiteralPath $logPath)) {
            throw "MetaEditor did not produce a compile log for $baseName."
        }
        $logText = Get-Content -LiteralPath $logPath -Raw
        $zeroErrorSummary = '(?im)^\s*(?:Result:\s*)?0\s+errors?\s*,\s*\d+\s+warnings?(?:\b.*)?$'
        if ($logText -notmatch $zeroErrorSummary) {
            throw "Compile log does not contain an exact zero-error summary for $baseName. Review: $logPath"
        }
        $warningMatch = [regex]::Match(
            $logText,
            '(?im)^\s*(?:Result:\s*)?0\s+errors?\s*,\s*(\d+)\s+warnings?'
        )
        $warningCount = $warningMatch.Groups[1].Value
        $editorVersion = (Get-Item -LiteralPath $editor).VersionInfo
        $sourceHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash

        if (-not (Test-Path -LiteralPath $compiledPath)) {
            throw "MetaEditor did not create the expected EX5 for $baseName."
        }
        if ((Get-Item -LiteralPath $compiledPath).Length -le 0) {
            throw "MetaEditor created an empty EX5 for $baseName."
        }

        # Destination names include a unique UTC build ID; no prior artifact is
        # replaced. Copy is therefore safe without a force/overwrite option.
        Copy-Item -LiteralPath $compiledPath -Destination $destination
        $hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
        @(
            "source=$source"
            "staged_source=$stagedSource"
            "metaeditor=$editor"
            "metaeditor_file_version=$($editorVersion.FileVersion)"
            "metaeditor_product_version=$($editorVersion.ProductVersion)"
            "build_id=$buildId"
            "source_sha256=$sourceHash"
            "process_exit_code=$metaEditorExitCode"
            "metaeditor_exit_code=$metaEditorExitCode"
            "error_count=0"
            "warning_count=$warningCount"
            "compile_errors=0"
            "compile_warnings=$warningCount"
            "compiled_at_utc=$([DateTime]::UtcNow.ToString('o'))"
            "ex5_sha256=$hash"
            "compile_log=$logPath"
            "lifecycle_include_sha256=$((Get-FileHash -LiteralPath (Join-Path $scriptDir '..\Include\MGX_Order_Lifecycle.mqh') -Algorithm SHA256).Hash)"
        ) | Set-Content -LiteralPath $manifestPath -Encoding UTF8

        Write-Host "EX5 compile output: $destination"
        Write-Host "SHA256: $hash"
        Write-Host "Manifest: $manifestPath"
        Write-Host "Review compiler warnings in: $logPath"
    }
}
finally {
    # Only the uniquely named temporary staging directory is removed.
    if (Test-Path -LiteralPath $stagingDir) {
        Remove-Item -LiteralPath $stagingDir -Recurse -Force
    }
}

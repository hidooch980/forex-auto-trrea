[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$MetaEditorPath,
    [string[]]$SourcePaths = @(
        (Join-Path $PSScriptRoot "..\Experts\MGX_Risk_Manager.mq5"),
        (Join-Path $PSScriptRoot "..\Experts\MGX_TITAN_FX_Collector.mq5"),
        (Join-Path $PSScriptRoot "..\Scripts\MGX_Initialize_Risk_State.mq5"),
        (Join-Path $PSScriptRoot "..\Scripts\MGX_Reset_Drawdown_Lock.mq5")
    ),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "..\..\dist")
)

$ErrorActionPreference = "Stop"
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
            $lifecycleInclude = Join-Path $PSScriptRoot "..\\Include\\MGX_Order_Lifecycle.mqh"
            $resolvedInclude = (Resolve-Path -LiteralPath $lifecycleInclude).Path
            Copy-Item -LiteralPath $resolvedInclude -Destination (Join-Path $stagingDir "MGX_Order_Lifecycle.mqh")
        }
        $arguments = @('/compile:"' + $stagedSource + '"', '/log:"' + $logPath + '"')
        $process = Start-Process -FilePath $editor -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden

        if ($process.ExitCode -ne 0) {
            throw "MetaEditor returned non-zero exit code $($process.ExitCode) for $baseName."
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
            "process_exit_code=$($process.ExitCode)"
            "compile_errors=0"
            "compile_warnings=$warningCount"
            "compiled_at_utc=$([DateTime]::UtcNow.ToString('o'))"
            "ex5_sha256=$hash"
            "compile_log=$logPath"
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

        )
        if (-not $zeroErrorSummary.Success) {
            throw "Compile log does not contain an exact zero-error summary for $baseName. Review: $logPath"
        }
        $warningCount = $zeroErrorSummary.Groups[1].Value
        $editorVersion = (Get-Item -LiteralPath $editor).VersionInfo
        $sourceHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
        if (-not (Test-Path -LiteralPath $compiledPath)) {
            throw "MetaEditor did not create the expected EX5 for $baseName."
        }

        # Destination names include a unique UTC build ID; no prior artifact is
        # replaced. Copy is therefore safe without a force/overwrite option.
        Copy-Item -LiteralPath $compiledPath -Destination $destination
        $hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
        @(
            "source=$source"
            "staged_source=$stagedSource"
            "metaeditor=$editor"
            "process_exit_code=$($process.ExitCode)"
            "compiled_at_utc=$([DateTime]::UtcNow.ToString('o'))"
            "ex5_sha256=$hash"
            "compile_log=$logPath"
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

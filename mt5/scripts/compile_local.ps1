[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$MetaEditorPath,
    [string[]]$SourcePaths = @(
        (Join-Path $PSScriptRoot "..\Experts\MGX_Risk_Manager.mq5"),
        (Join-Path $PSScriptRoot "..\Experts\MGX_TITAN_FX_Collector.mq5")
    ),
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "..\..\dist")
)

$ErrorActionPreference = "Stop"
$editor = (Resolve-Path -LiteralPath $MetaEditorPath).Path
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$outputDir = (Resolve-Path -LiteralPath $OutputDirectory).Path

foreach ($sourcePath in $SourcePaths) {
    $source = (Resolve-Path -LiteralPath $sourcePath).Path
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension($source)
    $logPath = Join-Path $outputDir ($baseName + "_MetaEditor_Compile.log")
    $compiledPath = [System.IO.Path]::ChangeExtension($source, ".ex5")
    $destination = Join-Path $outputDir ($baseName + ".ex5")
    $manifestPath = Join-Path $outputDir ($baseName + "_BUILD_MANIFEST.txt")

    if (Test-Path -LiteralPath $compiledPath) { Remove-Item -LiteralPath $compiledPath -Force }
    if (Test-Path -LiteralPath $logPath) { Remove-Item -LiteralPath $logPath -Force }

    $arguments = @('/compile:"' + $source + '"', '/log:"' + $logPath + '"')
    $process = Start-Process -FilePath $editor -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden

    if ($process.ExitCode -ne 0) {
        throw "MetaEditor returned non-zero exit code $($process.ExitCode) for $baseName."
    }
    if (-not (Test-Path -LiteralPath $logPath)) {
        throw "MetaEditor did not produce a compile log for $baseName."
    }
    $logText = Get-Content -LiteralPath $logPath -Raw
    $zeroErrorSummary = '(?im)^\s*(?:Result:\s*)?0\s+errors?\s*,\s*\d+\s+warnings?(?:\b.*)?
    if ($logText -notmatch $zeroErrorSummary) {
        throw "Compile log does not contain an exact zero-error summary for $baseName. Review: $logPath"
    }
    if (-not (Test-Path -LiteralPath $compiledPath)) {
        throw "MetaEditor did not create the expected EX5 for $baseName."
    }

    Copy-Item -LiteralPath $compiledPath -Destination $destination -Force
    $hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
    @(
        "source=$source"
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

    if ($logText -notmatch $zeroErrorSummary) {
        throw "Compile log does not contain an exact zero-error summary for $baseName. Review: $logPath"
    }
    if (-not (Test-Path -LiteralPath $compiledPath)) {
        throw "MetaEditor did not create the expected EX5 for $baseName."
    }

    Copy-Item -LiteralPath $compiledPath -Destination $destination -Force
    $hash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
    @(
        "source=$source"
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

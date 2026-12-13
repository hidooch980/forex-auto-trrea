<#
.SYNOPSIS
Operator wrapper for the MGX fail-closed safe auto-updater (python -m mgx.auto_updater).

.DESCRIPTION
Runs check / apply / rollback / generate-manifest and returns the updater's exit code unchanged.
This script never enables execution, never compiles, and never talks to MetaTrader or a broker.
It does not fake results: every decision comes from mgx.auto_updater.

Exit codes: 0 ok, 2 blocked, 3 deferred (open position/order/lifecycle record or unknown state),
4 applied then automatically rolled back, 5 rollback failed (manual intervention required).

Apply and rollback need a position-state JSON file with integer fields open_positions,
active_orders and pending_lifecycle_records. A missing or unreadable file is treated as
"unknown" and defers the update (fail closed).

.EXAMPLE
.\update_mgx.ps1 -Action check -CandidatePath C:\mgx\candidate -TargetPath C:\mgx\install -PositionStatePath C:\mgx\state.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("check", "apply", "rollback", "generate-manifest")]
    [string]$Action,
    [string]$CandidatePath,
    [string]$TargetPath,
    [string]$PositionStatePath,
    [string]$RollbackPath,
    [string]$SnapshotName,
    [string]$Channel,
    [string]$ExpectedManifestSha256,
    [string]$Root,
    [string]$Version,
    [string]$GitCommit,
    [string]$OutputPath,
    [switch]$AllowOpenPositions,
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path

function Add-Option {
    param([System.Collections.Generic.List[string]]$List, [string]$Name, [string]$Value)
    if (-not [string]::IsNullOrWhiteSpace($Value)) {
        $List.Add($Name)
        $List.Add($Value)
    }
}

$arguments = New-Object 'System.Collections.Generic.List[string]'
$arguments.Add("-m")
$arguments.Add("mgx.auto_updater")
$arguments.Add($Action)

switch ($Action) {
    "generate-manifest" {
        if ([string]::IsNullOrWhiteSpace($Root)) { throw "-Root is required for generate-manifest" }
        Add-Option $arguments "--root" ((Resolve-Path -LiteralPath $Root).Path)
        Add-Option $arguments "--version" $Version
        Add-Option $arguments "--channel" $Channel
        Add-Option $arguments "--git-commit" $GitCommit
        Add-Option $arguments "--output" $OutputPath
    }
    "rollback" {
        if ([string]::IsNullOrWhiteSpace($TargetPath)) { throw "-TargetPath is required for rollback" }
        Add-Option $arguments "--target" ((Resolve-Path -LiteralPath $TargetPath).Path)
        Add-Option $arguments "--position-state" $PositionStatePath
        Add-Option $arguments "--rollback-dir" $RollbackPath
        Add-Option $arguments "--snapshot" $SnapshotName
        if ($AllowOpenPositions) { $arguments.Add("--allow-open-positions") }
    }
    default {
        if ([string]::IsNullOrWhiteSpace($CandidatePath) -or [string]::IsNullOrWhiteSpace($TargetPath)) {
            throw "-CandidatePath and -TargetPath are required for $Action"
        }
        Add-Option $arguments "--candidate" ((Resolve-Path -LiteralPath $CandidatePath).Path)
        Add-Option $arguments "--target" ((Resolve-Path -LiteralPath $TargetPath).Path)
        Add-Option $arguments "--position-state" $PositionStatePath
        Add-Option $arguments "--channel" $Channel
        Add-Option $arguments "--expected-manifest-sha256" $ExpectedManifestSha256
        if ($Action -eq "apply") { Add-Option $arguments "--rollback-dir" $RollbackPath }
    }
}

Push-Location -LiteralPath $repoRoot
try {
    & $PythonExe @arguments
    $code = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $code

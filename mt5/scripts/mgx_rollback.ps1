<#
.SYNOPSIS
MGX EA one-command rollback: restore a previous hash-recorded EX5 backup and pin auto-updates.

.DESCRIPTION
Works next to mgx_autoupdate.ps1 and uses the same lock file (mgx_autoupdate.lock) and log.

  mgx_rollback.ps1 -List                 list backups (commit held, recorded / actual hashes)
  mgx_rollback.ps1 -To previous          restore the newest backup whose build differs from what is installed
  mgx_rollback.ps1 -To <backup folder>   restore that backup (folder name or full path)
  mgx_rollback.ps1 -Status               show installed hashes and pin state
  mgx_rollback.ps1 -Unpin                resume auto-updates

A backup is only restorable when it contains backup_manifest.json (recorded SHA-256 of every
file). Every file is verified against those recorded hashes before anything is installed, and
the installed files are verified again afterwards. The files being replaced are backed up first
(rollback_<ts>_<commit8>), so a rollback can itself be undone. After a successful rollback the
state file is marked pinned, and the auto-updater logs "pinned, skipping" until -Unpin.

All four files are staged next to their targets first; if any replace or post-check fails, the
files already replaced are put back from the pre-rollback backup.

Safety rules (same as the updater):
- never closes or kills MetaTrader 5
- never touches MGX_RiskState_* files, terminal global variables, preset files or EA inputs
- only writes the four allow-listed *.ex5 names under MQL5\Experts or MQL5\Scripts

Exit codes: 0 ok, 1 refused or failed (nothing left changed), 2 bad usage.
#>
[CmdletBinding()]
param(
    [switch]$List,
    [string]$To = "",
    [switch]$Unpin,
    [switch]$Status,
    [string]$Root = "C:\Users\MOLLAZEHI\mgx_autoupdate",
    [string]$DataDir = "C:\Users\MOLLAZEHI\AppData\Roaming\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075",
    [string]$BackupRoot = "C:\Users\MOLLAZEHI\mgx_before_backup"
)

$ErrorActionPreference = "Stop"

$AllowList = [ordered]@{
    "MGX_Risk_Manager.ex5"          = "expert"
    "MGX_TITAN_FX_Collector.ex5"    = "expert"
    "MGX_Initialize_Risk_State.ex5" = "script"
    "MGX_Reset_Drawdown_Lock.ex5"   = "script"
}

$LogPath = Join-Path $Root "mgx_autoupdate.log"
$StatePath = Join-Path $Root "state.json"
$LockPath = Join-Path $Root "mgx_autoupdate.lock"
$Mql5 = Join-Path $DataDir "MQL5"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $line = "{0} [{1}] [rollback] {2}" -f (Get-Date).ToString("yyyy-MM-dd HH:mm:ss"), $Level, $Message
    Add-Content -LiteralPath $LogPath -Value $line -Encoding UTF8
    Write-Host $line
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-Sha256OrEmpty {
    param([string]$Path)
    try { if (Test-Path -LiteralPath $Path) { return Get-Sha256 $Path } } catch { }
    return ""
}

function Get-TargetPath {
    param([string]$Name, [string]$Kind)
    $folder = if ($Kind -eq "expert") { "Experts" } else { "Scripts" }
    $base = Join-Path $Mql5 $folder
    $default = Join-Path $base ("MGX\" + $Name)
    if (Test-Path -LiteralPath $default) { return $default }
    $hit = Get-ChildItem -LiteralPath $base -Recurse -Filter $Name -File -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '\\MGX_Demo_' } | Select-Object -First 1
    if ($hit) { return $hit.FullName }
    return $default
}

function Assert-SafeTarget {
    param([string]$Path)
    $full = [IO.Path]::GetFullPath($Path)
    $allowedA = [IO.Path]::GetFullPath((Join-Path $Mql5 "Experts")) + "\"
    $allowedB = [IO.Path]::GetFullPath((Join-Path $Mql5 "Scripts")) + "\"
    $name = [IO.Path]::GetFileName($full)
    $ok = ($full.StartsWith($allowedA, [StringComparison]::OrdinalIgnoreCase) -or $full.StartsWith($allowedB, [StringComparison]::OrdinalIgnoreCase)) -and $AllowList.Contains($name)
    if (-not $ok) { throw "refusing to write outside the allow-listed EX5 targets: $full" }
}

function Read-State {
    if (-not (Test-Path -LiteralPath $StatePath)) { return $null }
    try { return Get-Content -LiteralPath $StatePath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { return $null }
}

function Save-StateObject {
    param($State)
    $tmpState = "$StatePath.new"
    ($State | ConvertTo-Json -Depth 6) | Set-Content -LiteralPath $tmpState -Encoding UTF8
    Move-Item -LiteralPath $tmpState -Destination $StatePath -Force
}

function Get-Installed {
    $h = [ordered]@{}
    foreach ($name in $AllowList.Keys) { $h[$name] = Get-Sha256OrEmpty (Get-TargetPath -Name $name -Kind $AllowList[$name]) }
    return $h
}

function Get-BackupInfo {
    # Describes one backup folder: recorded manifest (if any), files found, commit held.
    param([IO.DirectoryInfo]$Dir)
    $info = [ordered]@{ Name = $Dir.Name; Path = $Dir.FullName; Created = $Dir.CreationTime; Holds = "unknown"; ReplacedBy = ""; Recorded = $false; Files = [ordered]@{}; Problems = @() }
    if ($Dir.Name -match '^(autoupdate|rollback)_\d{8}_\d{6}_([0-9a-f]{8}|unknown)$') { $info.ReplacedBy = $Matches[2] }
    $manPath = Join-Path $Dir.FullName "backup_manifest.json"
    $man = $null
    if (Test-Path -LiteralPath $manPath) {
        try { $man = Get-Content -LiteralPath $manPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $info.Problems += "backup_manifest.json unreadable" }
    } else {
        $info.Problems += "no backup_manifest.json (hashes not recorded)"
    }
    if ($man) {
        $info.Recorded = $true
        if ($man.holds_commit) { $info.Holds = [string]$man.holds_commit }
        if ($man.replaced_by_commit) { $info.ReplacedBy = [string]$man.replaced_by_commit }
        foreach ($name in $AllowList.Keys) {
            $e = $man.files.$name
            if (-not $e) { $info.Problems += "$name not recorded"; continue }
            $rel = [string]$e.rel
            if (-not $rel -or $rel.Contains("..") -or [IO.Path]::IsPathRooted($rel) -or [IO.Path]::GetFileName($rel) -ne $name) { $info.Problems += "bad recorded path for $name"; continue }
            $p = Join-Path $Dir.FullName $rel
            $rec = ([string]$e.sha256).ToLowerInvariant()
            if ($rec -notmatch '^[0-9a-f]{64}$') { $info.Problems += "bad recorded sha256 for $name"; continue }
            $actual = Get-Sha256OrEmpty $p
            $info.Files[$name] = [pscustomobject]@{ Path = $p; Recorded = $rec; Actual = $actual; Ok = ($actual -eq $rec) }
            if ($actual -eq "") { $info.Problems += "$name missing" }
            elseif ($actual -ne $rec) { $info.Problems += "$name TAMPERED (recorded $rec, actual $actual)" }
        }
    } else {
        foreach ($name in $AllowList.Keys) {
            $hit = Get-ChildItem -LiteralPath $Dir.FullName -Recurse -Filter $name -File -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($hit) { $info.Files[$name] = [pscustomobject]@{ Path = $hit.FullName; Recorded = ""; Actual = (Get-Sha256OrEmpty $hit.FullName); Ok = $false } }
        }
    }
    $info.Restorable = ($info.Recorded -and $info.Problems.Count -eq 0 -and $info.Files.Count -eq $AllowList.Count)
    return [pscustomobject]$info
}

function Get-Backups {
    if (-not (Test-Path -LiteralPath $BackupRoot)) { return @() }
    $dirs = @(Get-ChildItem -LiteralPath $BackupRoot -Directory | Where-Object { $_.Name -match '^(autoupdate|rollback)_\d{8}_\d{6}_' } | Sort-Object Name -Descending)
    return @($dirs | ForEach-Object { Get-BackupInfo $_ })
}

function Test-SameBuild {
    param($Info, $Installed)
    foreach ($name in $AllowList.Keys) {
        if (-not $Info.Files.Contains($name)) { return $false }
        if ($Info.Files[$name].Actual -ne $Installed[$name]) { return $false }
    }
    return $true
}

function Show-List {
    $installed = Get-Installed
    $state = Read-State
    Write-Host ("Installed: state commit={0} pinned={1}" -f $(if ($state) { $state.commit } else { "?" }), $(if ($state -and $state.pinned) { "YES (since " + $state.pinned_at + ")" } else { "no" }))
    foreach ($name in $AllowList.Keys) { Write-Host ("  {0,-30} {1}" -f $name, $installed[$name]) }
    $backups = Get-Backups
    if ($backups.Count -eq 0) { Write-Host "No autoupdate/rollback backups in $BackupRoot"; return }
    foreach ($b in $backups) {
        $same = if (Test-SameBuild $b $installed) { " [= installed]" } else { "" }
        $st = if ($b.Restorable) { "restorable" } else { "NOT restorable: " + ($b.Problems -join "; ") }
        Write-Host ""
        Write-Host ("{0}  holds={1}  replaced_by={2}  {3}{4}" -f $b.Name, $b.Holds, $b.ReplacedBy, $st, $same)
        foreach ($name in $AllowList.Keys) {
            if ($b.Files.Contains($name)) {
                $f = $b.Files[$name]
                $mark = if (-not $b.Recorded) { "unrecorded" } elseif ($f.Ok) { "ok" } else { "MISMATCH" }
                Write-Host ("  {0,-30} sha256={1} [{2}]" -f $name, $f.Actual, $mark)
            } else { Write-Host ("  {0,-30} (absent)" -f $name) }
        }
    }
}

function Show-Status {
    $installed = Get-Installed
    $state = Read-State
    Write-Host ("state commit={0} pinned={1}" -f $(if ($state) { $state.commit } else { "?" }), $(if ($state -and $state.pinned) { "YES since " + $state.pinned_at + " (backup " + $state.pinned_backup + ")" } else { "no" }))
    foreach ($name in $AllowList.Keys) { Write-Host ("  {0,-30} {1}" -f $name, $installed[$name]) }
}

function Write-BackupManifest {
    param([string]$Dir, [string]$Holds, [string]$ReplacedBy, $Entries)
    $m = [ordered]@{ schema = 1; created_at = (Get-Date).ToString("o"); holds_commit = $Holds; replaced_by_commit = $ReplacedBy; files = [ordered]@{} }
    foreach ($k in $Entries.Keys) { $m.files[$k] = $Entries[$k] }
    ($m | ConvertTo-Json -Depth 5) | Set-Content -LiteralPath (Join-Path $Dir "backup_manifest.json") -Encoding UTF8
}

function Set-FileAtomically {
    # Copy source next to target, verify, then rename over the target.
    param([string]$Source, [string]$Target, [string]$Want, [string]$Suffix)
    Assert-SafeTarget $Target
    $staged = $Target + $Suffix
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Target) | Out-Null
    Copy-Item -LiteralPath $Source -Destination $staged -Force
    if ((Get-Sha256 $staged) -ne $Want) { Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue; throw "staged copy hash mismatch for $Target" }
    if (Test-Path -LiteralPath $Target) { [IO.File]::Replace($staged, $Target, [NullString]::Value, $true) }
    else { Move-Item -LiteralPath $staged -Destination $Target }
}

function Invoke-Rollback {
    param([string]$Which)
    $installed = Get-Installed
    $state = Read-State
    $backups = Get-Backups
    $pick = $null
    if ($Which -eq "previous") {
        foreach ($b in $backups) {
            if (Test-SameBuild $b $installed) { continue }
            $pick = $b
            break
        }
        if (-not $pick) { Write-Log "rollback -To previous: no backup holds a different build; nothing to do" "WARN"; return 1 }
    } else {
        $full = if ([IO.Path]::IsPathRooted($Which)) { $Which } else { Join-Path $BackupRoot $Which }
        $full = [IO.Path]::GetFullPath($full).TrimEnd("\")
        $parent = [IO.Path]::GetFullPath($BackupRoot).TrimEnd("\")
        if ((Split-Path -Parent $full) -ne $parent) { Write-Log "rollback refused: '$Which' is not a backup folder directly under $BackupRoot" "ERROR"; return 1 }
        $pick = $backups | Where-Object { $_.Path.TrimEnd("\") -ieq $full } | Select-Object -First 1
        if (-not $pick) { Write-Log "rollback refused: backup '$Which' not found" "ERROR"; return 1 }
    }
    Write-Log ("rollback -To {0}: selected {1} (holds {2})" -f $Which, $pick.Name, $pick.Holds)

    if (-not $pick.Restorable) {
        Write-Log ("rollback REFUSED for {0}: {1}; nothing changed" -f $pick.Name, ($pick.Problems -join "; ")) "ERROR"
        return 1
    }
    if (Test-SameBuild $pick $installed) { Write-Log "installed files already match backup $($pick.Name); nothing to do"; return 0 }

    # targets
    $plan = @()
    foreach ($name in $AllowList.Keys) {
        $target = Get-TargetPath -Name $name -Kind $AllowList[$name]
        Assert-SafeTarget $target
        $plan += [pscustomobject]@{ Name = $name; Target = $target; Source = $pick.Files[$name].Path; Want = $pick.Files[$name].Recorded; Before = $installed[$name] }
    }

    # back up what is installed now (all four), with recorded hashes
    $fromCommit = if ($state -and $state.commit) { [string]$state.commit } else { "unknown" }
    $tag = if ($fromCommit -match '^[0-9a-f]{40}$') { $fromCommit.Substring(0, 8) } else { "unknown" }
    $preDir = Join-Path $BackupRoot ("rollback_{0}_{1}" -f (Get-Date).ToString("yyyyMMdd_HHmmss"), $tag)
    New-Item -ItemType Directory -Force -Path $preDir | Out-Null
    $entries = [ordered]@{}
    foreach ($p in $plan) {
        if (-not (Test-Path -LiteralPath $p.Target)) { continue }
        $rel = $p.Target.Substring($Mql5.Length).TrimStart("\")
        $bdst = Join-Path $preDir $rel
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $bdst) | Out-Null
        Copy-Item -LiteralPath $p.Target -Destination $bdst -Force
        $h = Get-Sha256 $bdst
        if ($h -ne $p.Before) { Write-Log "pre-rollback backup of $($p.Name) does not match installed file; aborting, nothing changed" "ERROR"; return 1 }
        $entries[$p.Name] = [ordered]@{ rel = $rel; sha256 = $h }
    }
    Write-BackupManifest -Dir $preDir -Holds $fromCommit -ReplacedBy ("rollback-to:" + $pick.Name) -Entries $entries
    Write-Log "pre-rollback backup written to $preDir"
    $canUndo = ($entries.Count -eq $AllowList.Count)

    # stage all four first
    $stagedOk = $true
    foreach ($p in $plan) {
        $staged = $p.Target + ".mgxrb"
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $p.Target) | Out-Null
            Copy-Item -LiteralPath $p.Source -Destination $staged -Force
            if ((Get-Sha256 $staged) -ne $p.Want) { throw "staged copy hash mismatch" }
        } catch { $stagedOk = $false; Write-Log "staging $($p.Name) failed: $($_.Exception.Message)" "ERROR" }
    }
    $done = @()
    $failed = -not $stagedOk
    if ($stagedOk) {
        foreach ($p in $plan) {
            $staged = $p.Target + ".mgxrb"
            try {
                if (Test-Path -LiteralPath $p.Target) { [IO.File]::Replace($staged, $p.Target, [NullString]::Value, $true) }
                else { Move-Item -LiteralPath $staged -Destination $p.Target }
                $done += $p
                Write-Log "restored $($p.Target)"
            } catch { $failed = $true; Write-Log "replace of $($p.Name) failed (locked?): $($_.Exception.Message)" "ERROR"; break }
        }
    }
    if (-not $failed) {
        foreach ($p in $plan) { if ((Get-Sha256OrEmpty $p.Target) -ne $p.Want) { $failed = $true; Write-Log "post-check: $($p.Name) does not match the backup" "ERROR" } }
    }
    foreach ($p in $plan) { $s = $p.Target + ".mgxrb"; if (Test-Path -LiteralPath $s) { Remove-Item -LiteralPath $s -Force -ErrorAction SilentlyContinue } }

    if ($failed) {
        if ($canUndo) {
            foreach ($p in $plan) {
                $rel = $p.Target.Substring($Mql5.Length).TrimStart("\")
                try { Set-FileAtomically -Source (Join-Path $preDir $rel) -Target $p.Target -Want $p.Before -Suffix ".mgxrb" } catch { Write-Log "UNDO of $($p.Name) failed: $($_.Exception.Message)" "ERROR" }
            }
            $bad = @($plan | Where-Object { (Get-Sha256OrEmpty $_.Target) -ne $_.Before }).Count
            Write-Log ("rollback FAILED; previous files put back ({0} still differ); state unchanged, not pinned" -f $bad) "ERROR"
        } else {
            Write-Log "rollback FAILED and some targets did not exist before, so no full undo copy exists; state unchanged, not pinned" "ERROR"
        }
        return 1
    }

    # state: record restored build, pin auto-updates
    $files = [ordered]@{}
    foreach ($p in $plan) { $files[$p.Name] = $p.Want }
    $held = if ($pick.Holds -match '^[0-9a-f]{40}$') { $pick.Holds } else { "rollback:" + $pick.Name }
    $new = [ordered]@{
        commit = $held; run_id = ""; built_at_utc = ""; applied_at = (Get-Date).ToString("o"); files = $files
        pinned = $true; pinned_at = (Get-Date).ToString("o"); pinned_backup = $pick.Name; pinned_from_commit = $fromCommit
    }
    Save-StateObject $new
    Write-Log ("rollback complete: {0} restored and verified (holds {1}); auto-updates PINNED until -Unpin" -f $pick.Name, $pick.Holds)
    return 0
}

function Invoke-Unpin {
    $state = Read-State
    if (-not $state) { Write-Log "unpin: no state file; nothing to do"; return 0 }
    if (-not $state.pinned) { Write-Log "unpin: auto-updates are not pinned; nothing to do"; return 0 }
    $state.pinned = $false
    $state | Add-Member -NotePropertyName unpinned_at -NotePropertyValue (Get-Date).ToString("o") -Force
    Save-StateObject $state
    Write-Log "unpin: auto-updates resumed; the next updater run installs the current mgx-main-latest build"
    return 0
}

$modes = @(@($List, $Unpin, $Status) | Where-Object { $_ }).Count + $(if ($To) { 1 } else { 0 })
if ($modes -ne 1) {
    Write-Host "usage: mgx_rollback.ps1 -List | -Status | -To previous|<backup folder> | -Unpin"
    exit 2
}
if ($List) { Show-List; exit 0 }
if ($Status) { Show-Status; exit 0 }

New-Item -ItemType Directory -Force -Path $Root | Out-Null
$lockStream = $null
try {
    $lockStream = New-Object IO.FileStream($LockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
} catch {
    Write-Log "another updater/rollback run holds the lock; try again in a minute" "WARN"
    exit 1
}
$code = 1
try {
    if ($Unpin) { $code = Invoke-Unpin } else { $code = Invoke-Rollback -Which $To }
} catch {
    Write-Log ("ERROR: " + $_.Exception.Message) "ERROR"
    $code = 1
} finally {
    if ($lockStream) { $lockStream.Dispose() }
}
exit $code

<#
.SYNOPSIS
MGX EA auto-updater: installs official, hash-verified EX5 builds from main.

.DESCRIPTION
Fetches mgx_manifest.json from the rolling GitHub Release (mgx-main-latest), then downloads
the EX5 files from the immutable per-commit release, verifies every SHA-256 against the
manifest and only then replaces the installed files. It only accepts manifests for
branch "main", the expected repository and 0 compile errors.

Safety rules (by design):
- never closes or kills MetaTrader 5; a locked file is skipped and logged
- never touches MGX_RiskState_* files, terminal global variables, preset files or EA inputs
- only writes *.ex5 files named in the allow-list under MQL5\Experts or MQL5\Scripts
- no manifest published yet (HTTP 404) or no network is a logged no-op
- single instance via an exclusive lock file; idempotent

Exit codes: 0 up to date / no-op / applied, 1 error or file skipped (will retry next run).
#>
[CmdletBinding()]
param(
    [string]$Repo = "hidooch980/forex-auto-trrea",
    [string]$BaseUrl = "https://github.com/hidooch980/forex-auto-trrea/releases/download",
    [string]$RollingTag = "mgx-main-latest",
    [string]$Root = "C:\Users\MOLLAZEHI\mgx_autoupdate",
    [string]$DataDir = "C:\Users\MOLLAZEHI\AppData\Roaming\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075",
    [string]$BackupRoot = "C:\Users\MOLLAZEHI\mgx_before_backup",
    [string]$SourceDir = "",
    [switch]$DryRun,
    [int]$MaxLogBytes = 524288,
    [int]$KeepLogs = 5,
    [int]$KeepBackups = 20
)

$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$AllowList = @{
    "MGX_Risk_Manager.ex5"          = "expert"
    "MGX_TITAN_FX_Collector.ex5"    = "expert"
    "MGX_Initialize_Risk_State.ex5" = "script"
    "MGX_Reset_Drawdown_Lock.ex5"   = "script"
}
$MaxFileBytes = 5MB

New-Item -ItemType Directory -Force -Path $Root | Out-Null
$LogPath = Join-Path $Root "mgx_autoupdate.log"
$StatePath = Join-Path $Root "state.json"
$LockPath = Join-Path $Root "mgx_autoupdate.lock"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $line = "{0} [{1}] {2}" -f (Get-Date).ToString("yyyy-MM-dd HH:mm:ss"), $Level, $Message
    Add-Content -LiteralPath $LogPath -Value $line -Encoding UTF8
    Write-Host $line
}

function Rotate-Log {
    if (-not (Test-Path -LiteralPath $LogPath)) { return }
    if ((Get-Item -LiteralPath $LogPath).Length -lt $MaxLogBytes) { return }
    for ($i = $KeepLogs - 1; $i -ge 1; $i--) {
        $src = "$LogPath.$i"
        $dst = "$LogPath." + ($i + 1)
        if (Test-Path -LiteralPath $src) { Move-Item -LiteralPath $src -Destination $dst -Force }
    }
    Move-Item -LiteralPath $LogPath -Destination "$LogPath.1" -Force
    $old = "$LogPath." + ($KeepLogs + 1)
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force }
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-Sha256OrEmpty {
    # Hash of an installed file; empty when it does not exist or is locked against reading.
    param([string]$Path)
    try { return Get-Sha256 $Path } catch { return "" }
}

function Get-Remote {
    # Returns @{ Ok; NotFound; Error } and writes the body to $OutFile.
    param([string]$Url, [string]$OutFile)
    try {
        Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing -TimeoutSec 60 | Out-Null
        return @{ Ok = $true; NotFound = $false; Error = "" }
    } catch {
        $status = 0
        if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
        return @{ Ok = $false; NotFound = ($status -eq 404); Error = $_.Exception.Message }
    }
}

function Get-Artifact {
    param([string]$Tag, [string]$Name, [string]$OutFile)
    if ($SourceDir) {
        $src = Join-Path $SourceDir $Name
        if (-not (Test-Path -LiteralPath $src)) { return @{ Ok = $false; NotFound = $true; Error = "missing in SourceDir" } }
        Copy-Item -LiteralPath $src -Destination $OutFile -Force
        return @{ Ok = $true; NotFound = $false; Error = "" }
    }
    return Get-Remote -Url ("{0}/{1}/{2}" -f $BaseUrl.TrimEnd("/"), $Tag, $Name) -OutFile $OutFile
}

function Read-Manifest {
    param([string]$Path)
    $m = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($m.schema -ne 1) { throw "unsupported manifest schema" }
    if ($m.repo -ne $Repo) { throw "manifest repo '$($m.repo)' is not $Repo" }
    if ($m.branch -ne "main") { throw "manifest branch '$($m.branch)' is not main" }
    if ($m.commit -notmatch '^[0-9a-f]{40}$') { throw "manifest commit is not a 40-char SHA" }
    $built = $null
    try { $built = ([datetime]$m.built_at_utc).ToUniversalTime() } catch { throw "manifest built_at_utc missing or invalid" }
    $m | Add-Member -NotePropertyName BuiltUtc -NotePropertyValue $built -Force
    $names = @($m.files | ForEach-Object { $_.name })
    if ($names.Count -ne $AllowList.Count) { throw "manifest must list exactly the $($AllowList.Count) known files" }
    foreach ($f in $m.files) {
        if (-not $AllowList.ContainsKey([string]$f.name)) { throw "file '$($f.name)' is not in the allow-list" }
        if ($f.kind -ne $AllowList[[string]$f.name]) { throw "wrong kind for $($f.name)" }
        if ([string]$f.sha256 -notmatch '^[0-9a-f]{64}$') { throw "bad sha256 for $($f.name)" }
        if ([int]$f.errors -ne 0) { throw "$($f.name) was built with $($f.errors) compile errors" }
        if ([int64]$f.size -le 0 -or [int64]$f.size -gt $MaxFileBytes) { throw "bad size for $($f.name)" }
    }
    return $m
}

function Get-TargetPath {
    param([string]$Name, [string]$Kind)
    $folder = if ($Kind -eq "expert") { "Experts" } else { "Scripts" }
    $base = Join-Path $DataDir ("MQL5\" + $folder)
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
    $allowedA = [IO.Path]::GetFullPath((Join-Path $DataDir "MQL5\Experts")) + "\"
    $allowedB = [IO.Path]::GetFullPath((Join-Path $DataDir "MQL5\Scripts")) + "\"
    $name = [IO.Path]::GetFileName($full)
    $ok = ($full.StartsWith($allowedA, [StringComparison]::OrdinalIgnoreCase) -or $full.StartsWith($allowedB, [StringComparison]::OrdinalIgnoreCase)) -and $AllowList.ContainsKey($name)
    if (-not $ok) { throw "refusing to write outside the allow-listed EX5 targets: $full" }
}

function Invoke-Update {
    $mode = if ($DryRun) { "dry-run" } else { "apply" }
    Write-Log "run start ($mode) repo=$Repo source=$(if ($SourceDir) { $SourceDir } else { 'github-release' })"

    # rollback pin: while state.json says pinned, install nothing (mgx_rollback.ps1 -Unpin clears it)
    if (-not $DryRun -and (Test-Path -LiteralPath $StatePath)) {
        $pinState = $null
        try { $pinState = Get-Content -LiteralPath $StatePath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $pinState = $null }
        if ($pinState -and $pinState.pinned -eq $true) {
            Write-Log ("pinned, skipping (rolled back to backup {0} at {1}); run mgx_rollback.ps1 -Unpin to resume auto-updates" -f $pinState.pinned_backup, $pinState.pinned_at)
            return
        }
    }

    $script:tmpDir = Join-Path $Root ("tmp_" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $script:tmpDir | Out-Null

    # 1. rolling manifest
    $rollingFile = Join-Path $script:tmpDir "rolling_manifest.json"
    $r = Get-Artifact -Tag $RollingTag -Name "mgx_manifest.json" -OutFile $rollingFile
    if (-not $r.Ok) {
        if ($r.NotFound) { Write-Log "no manifest published yet ($RollingTag not found); nothing to do" }
        else { Write-Log "manifest fetch failed: $($r.Error); will retry next run" "WARN"; $script:exitCode = 1 }
        return
    }
    $manifest = Read-Manifest -Path $rollingFile
    $commit = [string]$manifest.commit
    Write-Log "manifest: commit=$commit run_id=$($manifest.run_id) built=$($manifest.BuiltUtc.ToString('o'))"

    # 2. already deployed?
    $state = $null
    if (Test-Path -LiteralPath $StatePath) {
        try { $state = Get-Content -LiteralPath $StatePath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Write-Log "state file unreadable; treating as not deployed" "WARN" }
    }
    if ($state -and $state.commit -eq $commit) {
        Write-Log "already deployed commit $commit; nothing to do"
        return
    }
    if ($state -and $state.built_at_utc -and ($manifest.BuiltUtc -lt ([datetime]$state.built_at_utc).ToUniversalTime())) {
        Write-Log "manifest is older than the deployed build; refusing to downgrade" "WARN"
        return
    }

    # 3. immutable per-commit manifest must agree with the rolling one
    $tag = "mgx-main-" + $commit.Substring(0, 12)
    $commitFile = Join-Path $script:tmpDir "commit_manifest.json"
    $r = Get-Artifact -Tag $tag -Name "mgx_manifest.json" -OutFile $commitFile
    if (-not $r.Ok) { Write-Log "per-commit manifest ($tag) fetch failed: $($r.Error); will retry" "WARN"; $script:exitCode = 1; return }
    $cm = Read-Manifest -Path $commitFile
    if ($cm.commit -ne $commit) { throw "per-commit manifest commit mismatch" }
    foreach ($f in $manifest.files) {
        $same = @($cm.files | Where-Object { $_.name -eq $f.name -and $_.sha256 -eq $f.sha256 })
        if ($same.Count -ne 1) { throw "per-commit manifest disagrees with rolling manifest for $($f.name)" }
    }

    # 4. download and verify every file in temp
    $dlDir = Join-Path $script:tmpDir "dl"
    New-Item -ItemType Directory -Force -Path $dlDir | Out-Null
    foreach ($f in $cm.files) {
        $dst = Join-Path $dlDir $f.name
        $r = Get-Artifact -Tag $tag -Name $f.name -OutFile $dst
        if (-not $r.Ok) { Write-Log "download failed for $($f.name): $($r.Error); will retry" "WARN"; $script:exitCode = 1; return }
        $len = (Get-Item -LiteralPath $dst).Length
        $hash = Get-Sha256 $dst
        if ($len -ne [int64]$f.size -or $hash -ne $f.sha256) {
            Write-Log "HASH/SIZE MISMATCH for $($f.name): expected $($f.sha256) got $hash; nothing installed" "ERROR"
            $script:exitCode = 1
            return
        }
        Write-Log "verified $($f.name) sha256=$hash size=$len"
    }

    # 5. plan
    $plan = @()
    foreach ($f in $cm.files) {
        $target = Get-TargetPath -Name $f.name -Kind $f.kind
        Assert-SafeTarget $target
        $current = if (Test-Path -LiteralPath $target) { Get-Sha256OrEmpty $target } else { "" }
        $plan += [pscustomobject]@{ Name = $f.name; Target = $target; Source = (Join-Path $dlDir $f.name); Want = $f.sha256; Current = $current }
    }
    $changes = @($plan | Where-Object { $_.Current -ne $_.Want })
    $running = @(Get-Process -Name terminal64 -ErrorAction SilentlyContinue).Count -gt 0
    Write-Log ("plan: {0} of {1} files differ; MT5 running={2} (never touched)" -f $changes.Count, $plan.Count, $running)

    function Save-State {
        $s = [ordered]@{ commit = $commit; run_id = [string]$manifest.run_id; built_at_utc = $manifest.BuiltUtc.ToString("o"); applied_at = (Get-Date).ToString("o"); files = @{} }
        foreach ($p in $plan) { $s.files[$p.Name] = $p.Want }
        $tmpState = "$StatePath.new"
        ($s | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $tmpState -Encoding UTF8
        Move-Item -LiteralPath $tmpState -Destination $StatePath -Force
    }

    if ($DryRun) {
        foreach ($c in $changes) { Write-Log "dry-run: would replace $($c.Target)" }
        Write-Log "dry-run: no files changed, state not updated"
        return
    }

    if ($changes.Count -eq 0) {
        Write-Log "installed files already match commit $commit; recording state only"
        Save-State
        return
    }

    # 6. backup (all installed allow-listed files, so the backup can be restored as a whole)
    #    plus backup_manifest.json recording each file's SHA-256 and the commit it holds (used by mgx_rollback.ps1)
    $stamp = (Get-Date).ToString("yyyyMMdd_HHmmss")
    $backupDir = Join-Path $BackupRoot ("autoupdate_{0}_{1}" -f $stamp, $commit.Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    $backupEntries = [ordered]@{}
    foreach ($p in $plan) {
        if (Test-Path -LiteralPath $p.Target) {
            $rel = $p.Target.Substring((Join-Path $DataDir "MQL5").Length).TrimStart("\")
            $bdst = Join-Path $backupDir $rel
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $bdst) | Out-Null
            try {
                Copy-Item -LiteralPath $p.Target -Destination $bdst -Force
                $backupEntries[$p.Name] = [ordered]@{ rel = $rel; sha256 = (Get-Sha256 $bdst) }
            } catch { Write-Log "backup of $($p.Name) failed (locked?): $($_.Exception.Message)" "WARN" }
        }
    }
    $heldCommit = if ($state -and $state.commit) { [string]$state.commit } else { "unknown" }
    $bm = [ordered]@{ schema = 1; created_at = (Get-Date).ToString("o"); holds_commit = $heldCommit; replaced_by_commit = $commit; files = $backupEntries }
    try { ($bm | ConvertTo-Json -Depth 5) | Set-Content -LiteralPath (Join-Path $backupDir "backup_manifest.json") -Encoding UTF8 } catch { Write-Log "backup manifest not written: $($_.Exception.Message)" "WARN" }
    Write-Log "backup written to $backupDir"

    # 7. replace: copy next to target, verify, then rename over the old file
    $skipped = 0
    foreach ($c in $changes) {
        $staged = $c.Target + ".mgxnew"
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $c.Target) | Out-Null
            Copy-Item -LiteralPath $c.Source -Destination $staged -Force
            if ((Get-Sha256 $staged) -ne $c.Want) { throw "staged copy hash mismatch" }
            if (Test-Path -LiteralPath $c.Target) {
                [IO.File]::Replace($staged, $c.Target, [NullString]::Value, $true)
            } else {
                Move-Item -LiteralPath $staged -Destination $c.Target
            }
            Write-Log "replaced $($c.Target)"
        } catch {
            $skipped++
            Write-Log "SKIPPED $($c.Name) (locked or error): $($_.Exception.Message)" "WARN"
            if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged -Force -ErrorAction SilentlyContinue }
        }
    }

    # 8. verify what is installed
    $bad = 0
    foreach ($p in $plan) {
        $now = if (Test-Path -LiteralPath $p.Target) { Get-Sha256OrEmpty $p.Target } else { "" }
        if ($now -ne $p.Want) { $bad++; Write-Log "post-check: $($p.Name) does not match the manifest yet" "WARN" }
    }
    if ($bad -eq 0) {
        Save-State
        Write-Log "update complete: commit $commit installed and verified"
    } else {
        Write-Log "update incomplete ($bad file(s) differ); state not advanced, will retry next run" "WARN"
        $script:exitCode = 1
    }

    # 9. prune old backups made by this script
    if (Test-Path -LiteralPath $BackupRoot) {
        $old = @(Get-ChildItem -LiteralPath $BackupRoot -Directory -Filter "autoupdate_*" | Sort-Object Name -Descending | Select-Object -Skip $KeepBackups)
        foreach ($d in $old) { Remove-Item -LiteralPath $d.FullName -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

Rotate-Log
$script:exitCode = 0
$script:tmpDir = $null
$lockStream = $null
try {
    $lockStream = New-Object IO.FileStream($LockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
} catch {
    Write-Log "another updater run holds the lock; skipping this run"
    exit 0
}
try {
    Invoke-Update
}
catch {
    Write-Log ("ERROR: " + $_.Exception.Message) "ERROR"
    $script:exitCode = 1
}
finally {
    if ($script:tmpDir -and (Test-Path -LiteralPath $script:tmpDir)) { Remove-Item -LiteralPath $script:tmpDir -Recurse -Force -ErrorAction SilentlyContinue }
    if ($lockStream) { $lockStream.Dispose() }
    Write-Log "run end (exit $script:exitCode)"
}
exit $script:exitCode

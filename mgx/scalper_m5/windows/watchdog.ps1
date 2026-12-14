# Every 10 minutes: restart the shadow runner if it is not running. Only ever stops its own shadow_live python process.
$root = 'C:\Users\MOLLAZEHI\mgx_scalper_shadow'
$out  = Join-Path $root 'out'
if (Test-Path (Join-Path $out 'DONE')) { exit 0 }
function Log($m) { Add-Content (Join-Path $out 'launcher.log') ("{0} | watchdog | {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'), $m) }
$proc = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*mgx.scalper_m5.shadow_live*' }
$hb = Join-Path $out 'heartbeat.json'
if ($proc -and (Test-Path $hb)) {
    $age = (New-TimeSpan -Start (Get-Item $hb).LastWriteTime -End (Get-Date)).TotalSeconds
    if ($age -gt 900) { Log ("heartbeat stale {0:N0}s; stopping hung shadow runner pid {1}" -f $age, $proc.ProcessId); Stop-Process -Id $proc.ProcessId -Force; $proc = $null }
}
if (-not $proc) { Log 'runner not running; starting'; & (Join-Path $root 'run_shadow.ps1') }

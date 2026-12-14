# Starts the forward shadow runner hidden, unless it is already running, finished (DONE) or MT5 is not running.
# It never launches, closes or restarts MT5.
$root = 'C:\Users\MOLLAZEHI\mgx_scalper_shadow'
$out  = Join-Path $root 'out'
New-Item -ItemType Directory -Force $out | Out-Null
function Log($m) { Add-Content (Join-Path $out 'launcher.log') ("{0} | {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'), $m) }
if (Test-Path (Join-Path $out 'DONE')) { exit 0 }
if (-not (Get-Process terminal64 -ErrorAction SilentlyContinue)) { Log 'terminal64.exe not running; not starting'; exit 3 }
$running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*mgx.scalper_m5.shadow_live*' }
if ($running) { exit 0 }
$py = 'C:\Users\MOLLAZEHI\mgx_g3_data\venv\Scripts\python.exe'
$p = Start-Process -FilePath $py -ArgumentList @('-m', 'mgx.scalper_m5.shadow_live', '--out', $out) -WorkingDirectory (Join-Path $root 'app') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $out 'stdout_latest.log') -RedirectStandardError (Join-Path $out 'stderr_latest.log') -PassThru
Log ("started pid {0}" -f $p.Id)

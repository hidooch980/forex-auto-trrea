# MGX Local Zero-Cost Operations Runbook

**Operating profile:** one local Windows workstation, local MetaTrader 5 terminal, GitHub for source/CI/artifacts, and a zero-dollar monthly infrastructure budget.

**Non-goals:** no VPS, hosted dashboard, domain, remote database, paid market/news API, cloud scheduler, broker credential service, or always-on remote runtime. No live order enablement is authorized by this runbook.

**Source baseline checked 2026-12-08:** mainline revision `5f56521daf8e80d42b1c769e1563fcfad8843234`; Python CI run `47946623326` completed successfully. This confirms repository Python/source checks only. It does not confirm local Control Center commissioning, MetaEditor compilation, EX5 output, MT5 Strategy Tester, demo forward or recovery testing. Re-check the current `main` SHA and Actions results before following this runbook, because later documentation/source commits will supersede this baseline.

## 1. What runs where

| Component | Runtime | Data boundary |
|---|---|---|
| Git repository and CI | GitHub | Source, tests, reviewed source artifacts only |
| Control Center | Local Python process | Binds to 127.0.0.1; local SQLite files |
| MT5 Risk Manager EA | Local MT5 terminal | Broker interaction only within the terminal; new entries remain disabled by default |
| TITAN FX Collector | Local MT5 terminal | Read-only quotes written to local MQL5/Files CSV; no network upload |
| Python importer/research modules | Local Python process/CLI | Imports operator-supplied local CSV and local journal data |
| News, COT, options, sentiment, crypto feeds | Not connected | No live provider or invented data |

The Collector captures the attached chart symbol on ticks and samples other selected Market Watch symbols periodically. It is not a complete tick tape and does not provide news, COT, options, sentiment or crypto coverage. Quotes are not automatically transmitted to the Control Center or any remote destination.

## 2. Prerequisites

- Windows 10/11 workstation.
- Desktop MetaTrader 5 terminal installed and logged into a **demo account** for validation.
- MetaEditor installed with that terminal.
- Python 3.11 available on PATH.
- GitHub access to download the reviewed repository/source artifact.
- Sufficient local disk space and a Windows user account protected by a strong sign-in password.

Do not install remote-access agents, expose the local API to the LAN, or open inbound firewall ports for this profile.

## 3. Start the local Control Center

Open PowerShell and change to the repository directory, then:

```powershell
Set-Location .\apps\control_center
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### First-time local administrator bootstrap

The authentication database is intentionally not silently recreated. For the first startup only, create it using the documented bootstrap gate. Use a unique password of at least 14 characters; do not put it in a script, terminal command history, repository file or chat.

```powershell
$env:AUTH_BOOTSTRAP_EMPTY_DB = "true"
$env:ADMIN_USERNAME = Read-Host "Local MGX administrator username"
$secure = Read-Host "Local MGX administrator password" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
  $env:ADMIN_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
  $secure.Dispose()
}
$env:COOKIE_SECURE = "false"
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` on the same workstation and verify local login. Then stop the server with Ctrl+C and immediately clear bootstrap credentials from the shell:

```powershell
Remove-Item Env:AUTH_BOOTSTRAP_EMPTY_DB -ErrorAction SilentlyContinue
Remove-Item Env:ADMIN_USERNAME -ErrorAction SilentlyContinue
Remove-Item Env:ADMIN_PASSWORD -ErrorAction SilentlyContinue
```

For later starts, activate the virtual environment, set `$env:COOKIE_SECURE = "false"` for this localhost-only plain-HTTP development profile, and run:

```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Do not change the bind address to `0.0.0.0`. Do not port-forward 8000. The `COOKIE_SECURE=false` setting is only acceptable for localhost HTTP; it is not suitable for a public or LAN deployment. Keep the local SQLite database and backups on a disk protected by Windows account permissions and device encryption where available.

## 4. Prepare the local MT5 terminal

1. Open MT5 and choose a demo account. Do not use a live account for commissioning.
2. In MT5 choose **File → Open Data Folder**.
3. Copy `mt5/Experts/MGX_Risk_Manager.mq5` and `mt5/Experts/MGX_TITAN_FX_Collector.mq5` into `MQL5/Experts/`.
4. Copy the two risk-state scripts from `mt5/Scripts/` into `MQL5/Scripts/`.
5. Open each source in MetaEditor and compile with F7, or use the checked helper below.
6. Review every compiler warning; require zero errors and the expected EX5 output.
7. Keep the Risk Manager inputs `InpStartEnabled=false` and `InpAllowNewEntries=false`. Do not run the risk-state initializer against an existing account state. It is only for a genuinely new installation or a reviewed migration, with historical peak-equity evidence.
8. Attach the TITAN collector only when local CSV quote capture is intended. It is read-only and writes under `MQL5/Files/MGX/market_data/`.

### Reproducible local compile helper

From the repository root in PowerShell, supply the MetaEditor executable path:

```powershell
.\mt5\scripts\compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
```

The helper compiles the two Experts and two risk-state scripts from unique temporary staging copies. It does not delete source-side EX5 files or overwrite prior EX5 outputs or logs; each output, log and SHA-256 manifest receives a unique UTC build identifier. It requires a zero process exit code, a zero-error summary and each EX5 output. A source ZIP from GitHub Actions is not an EX5 binary. Retain the compile logs and manifests locally; do not publish account data or terminal logs containing personal information.

## 5. Local research workflow

1. Start the local Control Center at 127.0.0.1.
2. Start MT5 on the demo account and confirm the terminal is connected to its broker.
3. Use Market Watch to select only the instruments you intend to capture.
4. Attach the read-only TITAN collector to a chart. Confirm that the CSV file is created locally with schema version 2, `server_utc_offset_seconds`, bid/ask and quality fields. The collector records broker-server tick time plus the per-row server-to-UTC offset; the importer normalizes tick time to UTC before freshness checks.
5. Stop the collector and MT5 before importing or archiving a CSV if file access is locked.
6. Import only the local data file using the documented MGX importer and explicit instrument/venue mappings. Unknown symbols, stale records, invalid quotes and contract mismatches must remain rejected/quarantined.
7. Review research results as evidence-bound suggestions. Missing, stale, conflicting or unlicensed data must result in `WAIT` / `NO TRADE`.
8. Keep human approval mandatory. This local workflow does not connect the research council to EA order execution.

No claim of a live feed should be made solely because MT5 displays quotes. The local collector records only the symbols available in the terminal's Market Watch; data rights and broker terms still apply.

### Live local quote report loop (new; requires Windows MT5 terminal)

The following starts a local report-refresh process. It does not publish to the internet or send account data anywhere.

1. Keep the read-only TITAN collector attached to the intended MT5 chart. It writes the shared CSV at `MQL5/Files/MGX/market_data/`.
2. In a separate PowerShell window, from the repository root, start the watcher (replace paths with the actual local paths):
   ```powershell
   python -m mgx.live_report_watch --csv "C:\Users\<user>\AppData\Roaming\MetaQuotes\Terminal\<terminal-id>\MQL5\Files\MGX\market_data\quotes.csv" --journal "$HOME\.mgx\phase3.sqlite3" --report "$HOME\.mgx\live-report.json" --checkpoint "$HOME\.mgx\live-report-checkpoint.json" --poll-seconds 2 --max-age-seconds 30
   ```
3. The watcher imports from an immutable, newline-terminated CSV snapshot only after the file remains unchanged across polling intervals. It writes the local JSON report atomically and stores the collector file identity (device/inode) in its checkpoint. Partial final rows are not consumed; if the collector file identity changes or its size shrinks after checkpointing, the watcher stops for operator review. Stop with Ctrl+C.
4. Keep the CSV, SQLite journal, report and checkpoint at four distinct paths. The watcher rejects path collisions before opening the journal to prevent accidental source-data overwrite.
5. Start the Control Center locally and use the authenticated endpoint `GET /api/mgx/live-report?max_age_seconds=30` to read the current quote snapshot.
6. If the CSV is truncated, rotated, or replaced with a different device/inode identity, or becomes smaller than the checkpoint's recorded size, the watcher stops with an error. A legacy checkpoint without file identity is upgraded on its next successful report cycle. Do not delete the checkpoint to bypass this; preserve files and review the collector rotation/recovery first.
7. If the report says `NO_FRESH_QUOTES`, treat it as unavailable/stale. Do not substitute cached prices or label the feed live.

This report currently covers latest validated quotes only. It does not create OHLC candles, full tick history, technical trend/line analysis, news analysis, account exposure or trade permission. Those reports remain WAIT/unavailable until their own validated inputs and evidence are integrated. The watcher is not a Windows service; it runs only while the PC, MT5 and process remain active.


### Live local closed-OHLC analysis loop (requires Windows MT5 terminal)

This second local process refreshes closed-candle technical reports, including confirmed pivots, trendline candidates, horizontal support/resistance candidates, candlestick patterns and the current limited MTF candle-pattern context. It reads only the separate `closed_ohlc.csv` exporter; it does not turn quote ticks into candles.

1. Compile and attach `MGX_OHLC_ClosedBar_Exporter.mq5` to the demo MT5 terminal. Confirm its broker server UTC offset is verified for the exported historical period; do not assume the default offset is correct.
2. Keep the Market Watch symbol/timeframe set intentionally limited. The exporter only captures its configured symbols/timeframes while MT5 and the exporter are running.
3. In a separate PowerShell window, from the repository root, run:
   ```powershell
   python -m mgx.mt5_ohlc_live_watch --csv "C:\Users\<user>\AppData\Roaming\MetaQuotes\Terminal\<terminal-id>\MQL5\Files\MGX\market_data\closed_ohlc.csv" --output "$HOME\.mgx\live-ohlc-analysis.json" --poll-seconds 5 --max-age-seconds 7200
   ```
4. The watcher waits for a stable, complete newline-terminated CSV snapshot, then rebuilds the technical report bundle atomically. It detects file replacement, truncation and edits to already accepted historical bytes and stops for operator review. Keep input and output paths separate.
5. Review the JSON report's per-symbol/timeframe `data_quality`, trendline candidates, support/resistance candidates, pattern evidence and MTF conflicts. A `LIVE_OHLC_ANALYSIS_AVAILABLE` status means only that supplied closed bars pass validation and freshness checks; it is not proof of feed licensing, trading edge or execution readiness.
6. Stop with Ctrl+C. This is a foreground process, not a Windows service; it is not 24/7 and stops when the PC or process stops.

The report remains `NO_TRADE` with `execution_allowed=false`. MTF currently aggregates candle-pattern direction only; it is not a full trend-confluence model. News, COT, options, order flow, account-wide risk and EA execution are not connected by this watcher. Invalid CSV stops the process safely; preserve the CSV and logs for review rather than resetting or editing history.

## 6. Daily operating checklist

- [ ] Windows device is trusted, updated and protected by a strong sign-in.
- [ ] MT5 is connected to a demo account for validation.
- [ ] Correct account/server/symbol contract is visible in MT5; never infer broker identity from a symbol label.
- [ ] Collector is read-only and writes only to the local CSV path.
- [ ] CSV schema version 2 is present; legacy schema v1 files are archived/renamed rather than imported because they lack the broker UTC offset.
- [ ] No stale, future-dated, invalid or conflicting records are promoted.
- [ ] Control Center is bound only to 127.0.0.1 and is not exposed to the LAN or internet.
- [ ] Local database and research journal have a verified backup before maintenance.
- [ ] New EA entries remain disabled until all release gates are independently passed.
- [ ] Any unknown or failed state is treated as blocked, not automatically repaired by resetting risk history.

## 7. Backup and recovery

- Stop the Control Center before copying its SQLite database.
- Stop MT5 before copying local CSV files or other terminal data.
- Keep at least one dated backup on a separate local removable drive if available; encrypt the drive and protect it from unauthorized access.
- Do not overwrite or delete the account/Magic/broker-scoped risk-state snapshot to clear a lock.
- Verify a backup by restoring it to a separate test folder and checking that the application can read it.
- A local backup on the same disk is not protection against disk failure or theft. This zero-cost profile does not provide independent off-site recovery.


### Stale terminal-lock recovery (operator-controlled; fail-closed)

The EA deliberately does not reclaim an entry or daily-rollover mutex by timeout. A chart that appears frozen may resume later; automatically stealing its lock could allow two chart instances to submit orders or reset the daily equity baseline concurrently. A non-zero mutex therefore blocks new entries until an operator has established that every MGX chart instance is stopped.

1. Stop all MGX Expert Advisors on every chart in the affected MT5 terminal. Confirm no second terminal instance is connected to the same trading account. If uncertain, close MT5 completely.
2. Preserve the terminal's Bases, MQL5/Files, MQL5/Logs and MQL5/Profiles evidence plus the MGX durable risk snapshot. Do not delete, rename or edit the snapshot to clear a mutex.
3. Reopen MT5 without attaching the EA. In Tools → Global Variables (F3), inspect the MGX keys only after confirming the account/server/Magic scope from the EA inputs and terminal. Do not alter DAY, DAY_EQ, PEAK_EQ, DAILY_LOCK, DD_LOCK or any risk-state snapshot field.
4. If the entry mutex is non-zero, verify from the terminal that all MGX instances are stopped and that no order request is pending. Record the key name, value, timestamp and relevant terminal logs. Only the exact ENTRY_LOCK mutex may be reset to 0 after this verification; never reset DAY_ROLLOVER_LOCK by guesswork. If the key identity or state is ambiguous, leave it unchanged and keep the EA detached.
5. A non-zero DAY_ROLLOVER_LOCK, missing risk keys, malformed snapshot, or disagreement between terminal Global Variables and the durable snapshot is a hard stop. Do not manually clear it. Preserve evidence and require a reviewed recovery/migration procedure before restarting the EA.
6. Restart one chart only with new entries disabled. Confirm the panel reports a safe/paused state, durable risk state loads, broker identity matches, and the audit log has no recovery errors. Only then may ordinary demo-only validation resume; this procedure does not authorize enabling live entries.

Never use the Risk State Initializer or Reset Drawdown Lock script as a shortcut for stale mutex recovery. Those tools can alter risk history and require a separate, evidence-based migration or approval process.

## 8. Acceptance gates and current limitations

| Gate | Evidence needed | Status before workstation validation |
|---|---|---|
| GitHub source and Python CI | Exact-head passing workflows | Check current Actions result; not inferred from old runs |
| Local Control Center | Successful startup, local login, role/CSRF checks | Not yet run on operator workstation |
| MetaEditor compile | Four source files compile; zero errors; warnings reviewed; EX5 and hashes | Not yet run on operator workstation |
| MT5 demo validation | Strategy Tester report and demo forward evidence | Not yet run |
| Local quote ingestion | CSV schema, symbol mapping, freshness and replay checks | Source exists; operator workflow not yet verified |
| Restart/recovery | Terminal restart, file lock, concurrency and backup restore evidence | Not yet run on operator workstation |
| Live trading | Separate explicit approval after all gates | Disabled; not authorized |

The local zero-cost model can support a workstation-operated research workflow, but it is not 24/7 when the workstation, MT5 or Control Center is closed. It does not provide online multi-device access, centralized cloud monitoring, live news/COT/options feeds, autonomous provider polling, a remote database or unattended trading. The MT5 collector's local quotes are not a complete market history.

**Release rule:** do not call MGX production-ready, fully online or 100% operational until the workstation compile, Strategy Tester, demo, restart/recovery and independent risk/security gates have actual retained evidence. Live order execution remains disabled.


### Closed OHLC technical report workflow (Stage 3)

1. Copy `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5` to the local terminal's `MQL5/Experts/` folder and compile it in MetaEditor. This is separate from the quote collector.
2. Confirm the broker-server UTC offset for the exact historical period and set `InpServerUtcOffsetSeconds`. The exporter does not infer DST. If the broker's offset changed during the requested history, export separate verified periods or reject that history for UTC-based analysis.
3. Keep only the intended symbols in Market Watch. Attach the exporter to a demo terminal. It reads only closed bars (CopyRates shift 1) and writes `MQL5/Files/MGX/market_data/closed_ohlc.csv`.
4. Verify `bar_closed=true`, symbol/timeframe values, offset, and a sample of OHLC values against MT5's chart Data Window. Tick volume remains broker tick volume, not centralized traded volume.
5. Run `python -m mgx.mt5_ohlc_report_cli --csv "C:\\PATH\\TO\\MQL5\\Files\\MGX\\market_data\\closed_ohlc.csv" --output "$HOME\\.mgx\\closed-ohlc-reports.json" --max-age-seconds 7200`.
6. Review report freshness, pattern evidence and geometry candidates. All reports remain `NO_TRADE` with execution disabled. This pipeline does not place orders or enable EA entries.
7. MQL5 compilation, broker offset verification, MT5 chart comparison and demo runtime acceptance have not been performed by GitHub CI and must not be reported as passed until locally evidenced.


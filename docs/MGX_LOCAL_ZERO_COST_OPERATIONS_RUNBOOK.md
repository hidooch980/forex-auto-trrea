# MGX Local Zero-Cost Operations Runbook

**Operating profile:** one local Windows workstation, local MetaTrader 5 terminal, GitHub for source/CI/artifacts, and a zero-dollar monthly infrastructure budget.

**Non-goals:** no VPS, hosted dashboard, domain, remote database, paid market/news API, cloud scheduler, broker credential service, or always-on remote runtime. No live order enablement is authorized by this runbook.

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

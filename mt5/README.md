# MGX MetaTrader 5 Expert Advisor — GitHub-only, local terminal

**Product model:** GitHub stores source, documentation, tests and downloadable source artifacts. Expert Advisors run locally inside the user's MT5 terminal. No VPS, web host, domain, remote database, API service or always-on cloud process is required for the offline core.

## Durable account-risk state

The EA now maintains an account-and-Magic-scoped snapshot in the MT5 common Files folder:
`MGX_RiskState_<account-login>_<magic>_<broker-scope-hash>.csv`. It stores the broker-day key, day-start equity, all-time peak equity, the daily-loss latch and a separate lifetime equity-drawdown circuit-breaker latch in schema V3. V1 and V2 snapshots are read and migrated; V3 uses an unkeyed SHA-256 checksum (not a signature or anti-rollback anchor); an active V1 lock is conservatively migrated as a lifetime drawdown lock. The record includes a schema identifier and checksum; updates use a temporary file followed by a same-folder move. A separate lock file is opened without shared-access flags so simultaneous charts cannot write the snapshot concurrently. Terminal Global Variables remain a fast shared cache only; they are restored from the durable snapshot after their four-week inactivity expiry.

Risk state is scoped to account login, Magic Number and broker-server identity; broker identity is hashed into both the terminal-global-variable namespace and the local snapshot filename. Unscoped legacy Global Variables are never imported automatically because they cannot prove which broker account they belonged to. A missing, corrupt, incomplete or identity-mismatched snapshot blocks new entries. For a genuinely new installation or a reviewed migration, run `Scripts/MGX_Initialize_Risk_State.mq5` manually once. The initializer requires a confirmation toggle, an exact account/Magic/broker-specific approval phrase and a manually supplied historical peak equity; it refuses to overwrite an existing state file. The separate `Scripts/MGX_Reset_Drawdown_Lock.mq5` utility can clear only the lifetime drawdown latch after explicit confirmation, exact account/Magic/broker phrase and operator attestation that all MGX EAs are detached; it creates a pre-reset backup and preserves the historical peak and daily-loss latch. Its initial daily-loss lock defaults to ON; clearing that lock requires an explicit operator setting. Set the peak to current equity only for a genuinely new risk history. If historical peak evidence is unavailable, do not reinitialize until the account history has been reviewed.

The snapshot is local terminal storage, not an independent external backup or anti-rollback anchor. MetaEditor compilation and real multi-chart/restart testing are still required; source tests do not establish MQL5 runtime correctness.

## Included MT5 source

- `MGX_Risk_Manager.mq5` — baseline EMA/RSI/ATR strategy and local account-risk guard. New entries remain disabled by default.
- `MGX_TITAN_FX_Collector.mq5` — read-only local market-data collector.
- The collector writes CSV under `MQL5/Files/MGX/market_data/quotes.csv`; it does not transmit data over a network.
- The collector writes CSV schema version 2. Each row records the broker-server tick timestamp, the contemporaneous `server_utc_offset_seconds` (`TimeTradeServer() - TimeGMT()`), and the ISO-8601 UTC receive time. The Python importer normalizes the source tick timestamp to UTC before freshness checks and preserves the offset in the evidence payload. Schema v1 files are rejected; archive/rename them before starting a new v2 file. The collector does not read account identity, server name, balance, equity, margin, login, leverage or profit fields.
- The attached chart symbol is captured through `OnTick`; other selected Market Watch symbols are sampled on a timer. Timer sampling can miss intermediate ticks and is labelled `POLL_LATEST`, not a complete tick tape.
- Existing CSV headers are validated before append. A legacy/incompatible header causes a safe refusal to append, preventing column shifts; rename the old file or choose a new `InpOutputFile`.
- If a CSV write fails, collection pauses, the file handle is closed and reopening is retried on the timer. Collection resumes only after a successful reopen.

## On-chart dashboard (inside the single EX5)

`MGX_Risk_Manager.mq5` draws a dark, collapsible dashboard (chart objects prefixed `MGX_DB_`) controlled by `InpShowDashboard` (default `true`) and `InpDashboardCorner`; the DOCK button cycles the four chart corners and the `-` / `+` button collapses it to the status pill. It replaces the legacy `Comment()` control-center text while active; with `InpShowDashboard=false` the legacy panel is unchanged. It shows account/profile, hedging verification, live spread, margin level, balance/equity/floating P/L, daily and total drawdown bars against their limits, the remaining daily risk budget, the durable risk state, every safety lock and filter, and the open-position count. Unavailable values are shown as `N/A`.

It is display plus guarded controls only. **PAUSE NEW ENTRIES** is the only active control and only moves toward safety. **RESUME ENTRIES** and **CLOSE ALL / WIN / LOSS** are greyed `[LOCKED]`; a click re-checks the gates, is refused, and is written to the audit CSV as `DASHBOARD_ACTION_REFUSED_LOCKED`. The dashboard never clears `PAUSED` and has no order path. It is disabled in a non-visual Strategy Tester and in optimization, refreshes at most every 750 ms (plus a 1 s timer), and removes every `MGX_DB_` object in `OnDeinit`. It has not been verified on a live MT5 chart yet.

## SGB prop-rule overlay and device ID

`InpPropRuleSet` (default `NONE`) adds a stricter-only Sarmayegozar Bartar (SGB) overlay: daily 5% / total 12% / open-risk 3% (2% for 100k/200k) rules with safety buffers, a profit-target lock, Plan A deadlines and the crypto weekend block. SGB forbids automated-trading EAs, so under an SGB rule set the EA never originates entries. The dashboard shows a "PROP RULES - SGB" section and a Device ID (a hash of the MT5 installation paths, not a hardware ID); `InpExpectedDeviceId` keeps entries blocked on a mismatch. Details and sources: `mt5/docs/PROP_SGB_RULES.md`.

## Risk Manager safeguards

- Risk-percent sizing uses `OrderCalcProfit` in account currency; failed or invalid calculations block entry.
- Volume normalization follows broker volume min/max/step.
- Aggregate open stop-risk is checked across all account positions before any new entry; a position without a valid SL or a failed risk calculation blocks new entries. The total-position count and daily-trade count are Magic-scoped, not full-account limits. EA position management remains Magic-scoped when `InpManageOnlyThisMagic=true`.
- Quote validity and spread are rechecked at the order-send boundary, not only earlier in the tick flow.
- The cross-chart entry lock uses compare-and-swap and owner-checked release.
- Pre-trade sizing includes manually verified commission/fees, swap reserve and adverse slippage assumptions; entries are blocked until cost assumptions are explicitly verified. No automatic broker fee discovery exists.
- The original R baseline is associated with the exact deal's position identifier. Missing baselines are never reconstructed from a tightened stop; exit/partial-close deals cannot overwrite the missing-baseline sentinel.
- Daily-loss lock, equity peak and a separate lifetime drawdown lock are persisted in a local account/Magic/broker-scoped V3 snapshot with an unkeyed SHA-256 checksum; terminal Global Variables are only a cache. This is not a tamper-proof signature or anti-rollback anchor. Daily rollover may clear the daily-loss latch, but never clears the lifetime drawdown lock.
- Order, modify and close events are logged locally; accepted broker retcodes are distinguished from confirmed fills/changes.
- **Architecture requirement:** MGX is the sole research and trading-decision authority; the EA must be only a constrained MT5 terminal adapter. See [MGX EA Central Authority Contract](../docs/MGX_EA_CENTRAL_AUTHORITY_CONTRACT.md).
- **Current staged state:** `OnTick` now fails closed and does not invoke local signal generation, order entry, break-even, trailing-stop, or position-management logic. A source test enforces this event-loop boundary. Legacy signal/order functions and indicator initialization still remain in the file but are unreachable from `OnTick`; manual chart-event order controls and the old submission code remain technical debt behind the compile-time lock. No MGX command channel exists yet, so the EA is not integrated end-to-end.

## Build and verification

- The current PR check page is the source of truth for exact-head CI status; this README intentionally avoids pinning a commit or run IDs that become stale after documentation-only commits.
- Historical source artifact from merge commit `93f7075d392a2f9d5cbda4613a5ac074a885376d` was a ZIP, not a compiled EX5 (SHA-256: `dd2de151901bc2f1dbd76bfc93fd788822fdc32551ddcdc9e144ca244b159a28`). It is not the latest source artifact; obtain a fresh artifact from the current successful mainline workflow.
- Local helper: `mt5/scripts/compile_local.ps1`. It compiles both Experts and both risk-state scripts by default from unique temporary staging copies; it does not delete source-side EX5 files or overwrite previous build outputs/logs. Each EX5, log and SHA-256 manifest receives a unique UTC build identifier. The helper requires a zero MetaEditor process exit code, a log confirming zero errors and an EX5 output for each source.
- The helper has not been run here. MetaEditor is a Windows desktop application; MQL5 compile, Strategy Tester and demo-terminal verification remain mandatory before any release.

## Install / compile on Windows

1. Install desktop MetaTrader 5 and open File → Open Data Folder.
2. Copy the two Expert Advisor files from `mt5/Experts/` into `MQL5/Experts/`.
3. Copy the state initializer and drawdown-reset scripts from `mt5/Scripts/` into `MQL5/Scripts/`.
4. Open each source in MetaEditor and compile with F7, or run:

```powershell
powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
```

5. Review compiler warnings and retain the generated logs and build manifests.
6. For initial EA tests, keep `InpStartEnabled=false` and `InpAllowNewEntries=false` and use a demo account.
7. Attach the collector only when local CSV market-data capture is needed.

## Release gates still required

- MetaEditor compile with zero errors and reviewed warnings.
- Strategy Tester with realistic spread, commission, swap and slippage assumptions, plus frozen out-of-sample review.
- Demo tests for netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, stop/freeze rules and concurrency.
- Independent security/risk review and explicit owner approval.
- Live trading remains disabled until all operational gates are satisfied.

No EA guarantees returns. Static Python tests do not prove compiler correctness, broker compatibility or profitability.


## Current verified status — 2026-12-09

- Main commit audited: `242bc19515758cb0bc933e9d84cc02497174f056`.
- Python CI run [48202518309](https://github.com/hidooch980/forex-auto-trrea/actions/runs/48202518309) and MT5 source validation run [48202518361](https://github.com/hidooch980/forex-auto-trrea/actions/runs/48202518361) completed successfully on that exact commit.
- These are Python/static source tests on Ubuntu. They do not run MetaEditor, compile MQL5, produce EX5 binaries, run Strategy Tester or verify broker behavior.
- No MetaEditor log/EX5 manifest, Strategy Tester report or demo forward-test evidence is currently recorded.
- Current canonical gate tracker: [Demo-First Completion Tracker](docs/DEMO_FIRST_COMPLETION_TRACKER.md).
- Current status: **NOT DEMO-VALIDATED**. Keep `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false` and `InpAllowNewEntries=false`.
- Aggregate open stop-risk includes all account positions. Total-position count, daily trade count and position management are Magic-scoped; the count limits are not full-account limits.
- Unknown order outcomes persist a fail-closed latch and are checked against broker orders, positions and history on restart. The latch requires operator review; this is not yet a complete durable order lifecycle journal.
- MIEDS/GFIMAC/OMNIBRAIN and currency exposure modules are not EA execution authorization gates. Do not claim otherwise.

## Local closed OHLC research exporter

- `MGX_OHLC_ClosedBar_Exporter.mq5` is a separate read-only Expert Advisor that exports closed bars only (CopyRates shift 1), by selected Market Watch symbol and M5/M15/M30/H1/H4/D1/W1 timeframe.
- Output: `MQL5/Files/MGX/market_data/closed_ohlc.csv`. It reads no account, position or order fields and never sends orders.
- Set `InpServerUtcOffsetSeconds` from the broker's documented server UTC offset for the historical period. Default zero is not a guess or automatic detection. DST transitions require separately verified offsets; do not assume one offset fits all history.
- Tick volume is explicitly labelled `BROKER_TICK`, not exchange volume. The exporter is a polling tool, not a complete tick tape.
- Strict local parser and report command: `python -m mgx.mt5_ohlc_report_cli --csv "C:\\PATH\\TO\\MQL5\\Files\\MGX\\market_data\\closed_ohlc.csv" --output "$HOME\\.mgx\\closed-ohlc-reports.json" --max-age-seconds 7200`.
- See `docs/MGX_MT5_CLOSED_OHLC_EXPORT_STAGE3.md` for schema, rejection rules and commissioning gates.
- Python CI does not compile this MQL5 source. MetaEditor compile and comparison against MT5 chart Data Window remain mandatory.


## Demo-first work priority — 2026-12-09

Development priority is now the MT5 Expert Advisor and its demo validation. No new research engines or data gateways should be added until the MT5 gates are evidenced.

- Canonical operator checklist and evidence ledger: [Demo-First Completion Tracker](docs/DEMO_FIRST_COMPLETION_TRACKER.md).
- Current verified baseline: main commit `a9a3b4efc8dd10f1a1f8f80b28dae2b9699261db`.
- Status remains **NOT READY**: no MetaEditor log/EX5, Strategy Tester report, or broker demo forward evidence has been supplied or verified.
- Keep `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false` and `InpAllowNewEntries=false`. Do not enable execution on a real account.
- GitHub MT5 workflow is Ubuntu source-contract validation and source-ZIP packaging only; it is not an MQL5 compiler or MT5 terminal test.

# vwap_mr M5 XAUUSD - 14-day forward SHADOW test (pre-registration)

Status: pre-registered BEFORE the run starts. Written and committed before deployment. Shadow only: no order is ever sent, checked, modified or closed.

## Why

PR #271 tick-level evaluation (docs/SCALPER_M5_XAUUSD_TICK_EVAL_2026-12-13.md): vwap_mr is **FAIL** under the pre-registered rule (4 walk-forward windows + holdout must all pass). It passed only the 2 most recent windows (PF 1.338 and 1.352, base costs) and failed the 3 older ones (PF 0.897 to 1.166). Because the historical data is used up, the only honest next evidence is a forward test of the frozen rules on data that does not exist yet.

## What is frozen (no change allowed during the run)

- Parameters, filters, costs and risk model: mgx/scalper_m5/preregistration.json, strategy "vwap_mr" only (orb is NOT run).
- Signal code: mgx/scalper_m5/strategy.py (vwap_mr_signals, unchanged). Fill/exit/commission/lot code: mgx/scalper_m5/sim.py (Costs, lots_for, Risk, metrics) and the same fill logic in shadow_live.Book, which a test proves identical to sim.tick_fill + sim.run_portfolio on a 16-day synthetic tick set (same trades, entries, exits, lots, PnL).
- File SHA-256 at registration (git commit that adds this document):
  - preregistration.json, strategy.py, sim.py: see "Frozen file hashes" below (filled by the commit that adds this file).
- Costs (base): commission 20 USD per million per side + 5 points slippage per side, real bid/ask spread. Informational stress book: 10 points slippage per side. The base book alone decides the verdict.
- Simulated account: 10,000 USD start, 0.25% risk per trade, 1% daily loss lock, 5% max-DD lock, one position at a time, lot step 0.01.

## Window

- Start = the moment the runner first attaches on the owner's demo MT5 (written to out/state.json and out/runner.log). End = start + 14 calendar days (336 hours). After the end no new entries are taken; an open simulated trade is allowed to finish, then the runner writes out/final_report.json and out/DONE and stops for good. The window is NOT extended or restarted if the result is disappointing.

## Pre-registered forward pass rule (base costs, whole window)

PASS only if all hold:

| Metric | Threshold |
|---|---|
| Trades | >= 30 |
| Profit factor | >= 1.2 |
| Expectancy per trade | >= 0 USD |
| Max drawdown of the simulated account | <= 5% |

- Trades < 30 -> "INCONCLUSIVE_TOO_FEW_TRADES". This is NOT a PASS and NOT evidence either way.
- Trades >= 30 but any other threshold missed -> FAIL.
- Expectation: historical vwap_mr produced 58-62 trades per 28 days, i.e. about 29-31 per 14 days, so the 30-trade minimum is borderline and INCONCLUSIVE is a realistic outcome. No re-registration or extension changes this verdict.
- Even a forward PASS would only justify further shadow/forward testing. SGB forbids automated EAs, so it would never authorise automated entries by itself.

## What the runner does

- Attaches (initialize by terminal path only, no login, no credentials) to the already running C:\Program Files\MetaTrader 5\terminal64.exe. It refuses to start if terminal64.exe is not running (never launches MT5), if the account is not login 67322490, or if the account trade mode is not DEMO. The account is re-checked every 60 s; on a change it stops.
- Read-only terminal calls only (allowlist enforced by test): initialize, shutdown, last_error, version, terminal_info, account_info, symbol_info, symbol_info_tick, copy_rates_from_pos, copy_ticks_from. No order, position, history or Market Watch call exists in the module.
- Builds the signal from the last 3000 closed MT5 M5 bars each time a bar closes; a signal at bar close is decided on the first tick at or after bar close and filled on live bid/ask plus slippage.
- Tick order is safe: ticks after the forming bar's end wait until that bar is registered, so a signal is never decided on a later tick than the first one.
- Logs every signal with its decision (TAKEN, SKIP_BUSY, SKIP_DAILY_LOSS_LOCK, SKIP_MAX_DD_LOCK, SKIP_LOTS_TOO_SMALL, SKIP_NO_TICK_DATA, SKIP_AFTER_END).

## Output (C:\Users\MOLLAZEHI\mgx_scalper_shadow\out\)

| File | Content |
|---|---|
| runner.log | Human log, Tehran wall-clock time on every line, heartbeat every 60 s |
| signals.jsonl, events.jsonl | Every signal / simulated open / simulated close, JSON lines |
| trades.csv, trades_stress.csv | Simulated closed trades (base / stress) |
| daily_summary.csv (+ _stress) | Per server day and cumulative: trades, win %, PF, net, max DD |
| summary.txt, summary.json | Current totals and verdict-if-stopped-now |
| heartbeat.json, state.json | Liveness and resume state |
| final_report.json, DONE | Written once at the end |
| launcher.log, stdout_latest.log, stderr_latest.log | Task launcher and crash output |

Times: bars and ticks are in MT5 server time (RoboForex, EET/EEST). Trade rows also carry a Tehran estimate derived from the server offset measured at start.

## Known deviations from the offline evaluation (stated up front)

- The regime ratio median is recomputed on a rolling 3000-bar window, so its 12-bar refresh phase differs from the offline run. Effect is limited to bars where the ratio sits very close to 0.6 or 2.5.
- Spread cap uses the MT5 bar spread field exactly like the offline bars.
- No news blackout (still no calendar), same as offline.
- Real MT5 sees real latency and requotes; the simulation does not.
- If the PC or MT5 is off, ticks are replayed from the terminal's tick history when it comes back; entries with no tick within 600 s of the bar close are skipped, same rule as offline. Downtime reduces the trade count.

## Deployment (Windows, owner's PC)

Install folder C:\Users\MOLLAZEHI\mgx_scalper_shadow\ (app\mgx\scalper_m5\..., scripts, out\). Python: existing venv C:\Users\MOLLAZEHI\mgx_g3_data\venv (has MetaTrader5 and numpy). Scheduled tasks (hidden, user MOLLAZEHI): "MGX Scalper Shadow" at logon and "MGX Scalper Shadow Watchdog" every 10 minutes. Scripts: mgx/scalper_m5/windows/. Install: copy mgx/scalper_m5/*.py + preregistration.json to app\mgx\scalper_m5\ and the windows scripts to the install root, run install.ps1.

Summary one-liner:

    Get-Content C:\Users\MOLLAZEHI\mgx_scalper_shadow\out\summary.txt

Safety: no EA file, input or risk state is touched; MT5 is never closed or restarted; the EA invariants (MGX_EXECUTION_BUILD_ENABLED false, InpStartEnabled=false, InpAllowNewEntries=false) are unchanged.

## Frozen file hashes
- mgx/scalper_m5/preregistration.json sha256 46b7e3c36afc9ebdee7ecfbc3fad2c5e078e4362ff68d8eb9dd527fccd4484cf
- mgx/scalper_m5/strategy.py sha256 ed51a9c7607c1c95bcf72d90a53727d4c591d4fe67d681585543957c02eadee6
- mgx/scalper_m5/sim.py sha256 88772e01c731d9a88ba64515e532237a8d31a1ea6c8f55fa4debd9a5e1bfbbbb

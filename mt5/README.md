# MGX MetaTrader 5 Expert Advisor — GitHub-only, local terminal

**Product model:** GitHub stores source, documentation, tests and downloadable source artifacts. Expert Advisors run locally inside the user's MT5 terminal. No VPS, web host, domain, remote database, API service or always-on cloud process is required.

## Included MT5 source

- MGX_Risk_Manager.mq5 — strategy/risk EA. New entries remain disabled by default.
- MGX_TITAN_FX_Collector.mq5 — read-only local market-data collector.
- The collector writes CSV under MQL5/Files/MGX/market_data/quotes.csv and does not transmit data over a network.
- The collector records market quote fields, symbol metadata, source tick time and local receive time. It does not read account identity, server name, balance, equity, margin, login, leverage or profit fields.
- The collector samples the attached chart symbol on ticks and other selected Market Watch symbols on a timer. Timer sampling can miss intermediate ticks; those records are labelled POLL_LATEST, not a complete tick tape.
- If a CSV write fails, collection pauses, the file handle is closed and reopening is retried on the timer. Collection resumes only after a successful reopen; review terminal logs for write-failure messages.

## Build and verification

- GitHub Actions validates source contracts and packages a source verification ZIP. It is not a compiled EX5.
- Local helper: mt5/scripts/compile_local.ps1. It compiles both Experts by default, requires a zero MetaEditor process exit code, a log confirming zero errors and an EX5 output, then writes SHA-256 manifests.
- The helper has not been run in GitHub CI because MetaEditor is a Windows desktop application. Run it on a Windows machine with MT5/MetaEditor installed.
- MQL5 compile, Strategy Tester and demo-terminal verification remain mandatory before any release.

## Install / compile on Windows

1. Install desktop MetaTrader 5 and open File → Open Data Folder.
2. Copy the two .mq5 files from mt5/Experts/ into MQL5/Experts/.
3. Open each source in MetaEditor and compile with F7, or run:

```powershell
powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
```

4. Review compiler warnings and retain the generated logs and build manifests.
5. For initial EA tests, use a demo account and keep InpStartEnabled=false and InpAllowNewEntries=false.
6. Attach the collector only when local CSV market-data capture is needed.

## Release gates still required

- MetaEditor compile with zero errors and reviewed warnings.
- Strategy Tester with realistic spread, commission, swap and slippage assumptions.
- Demo tests for netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, stop/freeze rules and concurrency.
- Independent security/risk review.
- Explicit owner approval after all gates; live trading remains disabled.

No EA guarantees returns. Static Python tests do not prove compiler correctness, broker compatibility or profitability.

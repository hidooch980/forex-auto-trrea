# MGX MetaTrader 5 Expert Advisor — GitHub-only, local terminal

**Product model:** GitHub stores source, documentation, tests and downloadable source artifacts. Expert Advisors run locally inside the user's MT5 terminal. No VPS, web host, domain, remote database, API service or always-on cloud process is required for the offline core.

## Durable account-risk state

The EA now maintains an account-and-Magic-scoped snapshot in the MT5 common Files folder:
`MGX_RiskState_<account-login>_<magic>_<broker-scope-hash>.csv`. It stores the broker-day key, day-start equity, all-time peak equity and the daily-loss latch. The record includes a schema identifier and checksum; updates use a temporary file followed by a same-folder move. A separate lock file is opened without shared-access flags so simultaneous charts cannot write the snapshot concurrently. Terminal Global Variables remain a fast shared cache only; they are restored from the durable snapshot after their four-week inactivity expiry.

Risk state is scoped to account login, Magic Number and broker-server identity; broker identity is hashed into both the terminal-global-variable namespace and the local snapshot filename. Unscoped legacy Global Variables are never imported automatically because they cannot prove which broker account they belonged to. A missing, corrupt, incomplete or identity-mismatched snapshot blocks new entries. For a genuinely new installation or a reviewed migration, run `Scripts/MGX_Initialize_Risk_State.mq5` manually once. The script requires a confirmation toggle, an exact account/Magic/broker-specific approval phrase and a manually supplied historical peak equity; it refuses to overwrite an existing state file. Its initial daily-loss lock defaults to ON; clearing that lock requires an explicit operator setting. Set the peak to current equity only for a genuinely new risk history. If historical peak evidence is unavailable, do not reinitialize until the account history has been reviewed.

The snapshot is local terminal storage, not an independent external backup or anti-rollback anchor. MetaEditor compilation and real multi-chart/restart testing are still required; source tests do not establish MQL5 runtime correctness.

## Included MT5 source

- `MGX_Risk_Manager.mq5` — baseline EMA/RSI/ATR strategy and local account-risk guard. New entries remain disabled by default.
- `MGX_TITAN_FX_Collector.mq5` — read-only local market-data collector.
- The collector writes CSV under `MQL5/Files/MGX/market_data/quotes.csv`; it does not transmit data over a network.
- The collector records market quote fields, symbol metadata, source tick time and ISO-8601 UTC receive time. It does not read account identity, server name, balance, equity, margin, login, leverage or profit fields.
- The attached chart symbol is captured through `OnTick`; other selected Market Watch symbols are sampled on a timer. Timer sampling can miss intermediate ticks and is labelled `POLL_LATEST`, not a complete tick tape.
- Existing CSV headers are validated before append. A legacy/incompatible header causes a safe refusal to append, preventing column shifts; rename the old file or choose a new `InpOutputFile`.
- If a CSV write fails, collection pauses, the file handle is closed and reopening is retried on the timer. Collection resumes only after a successful reopen.

## Risk Manager safeguards

- Risk-percent sizing uses `OrderCalcProfit` in account currency; failed or invalid calculations block entry.
- Volume normalization follows broker volume min/max/step.
- Aggregate open stop-risk is checked before sending an order; a position without a valid SL or a failed risk calculation blocks new entries.
- Quote validity and spread are rechecked at the order-send boundary, not only earlier in the tick flow.
- The cross-chart entry lock uses compare-and-swap and owner-checked release.
- The original R baseline is associated with the exact deal's position identifier. Missing baselines are never reconstructed from a tightened stop; exit/partial-close deals cannot overwrite the missing-baseline sentinel.
- Daily-loss lock and equity peak are persisted and synchronized across charts sharing the same account and Magic Number.
- Order, modify and close events are logged locally; accepted broker retcodes are distinguished from confirmed fills/changes.
- This is not a full connection to all MGX research engines. The EA's embedded signal remains a baseline strategy; MGX research modules remain separately governed until their typed data and review gates are connected and tested.

## Build and verification

- Latest exact PR head: `8040220df6ed3f86630c5267a921d920ad3cda5c` (the latest source-code revision is unchanged from tested code/test head `2f827787ad2753662f4939bd7bfdfd2d2ad1c7cd`; later commits only updated documentation).
- Exact latest-head GitHub checks passed: Python project checks #47777302721, MT5 source validation #47777302771, MGX Registry #47777302709 and MGX Broker Intelligence #47777302725; push Python checks #47777295918 also passed.
- Source artifact is a ZIP, not a compiled EX5. The artifact digest for the identical EA source revision is `sha256:384fc4a895fb040be23e1d8b05c3bd2573aa4252bbb57a731dcb18ce83e0c658`.
- Local helper: `mt5/scripts/compile_local.ps1`. It compiles both Experts by default, requires a zero MetaEditor process exit code, a log confirming zero errors and an EX5 output, then writes SHA-256 manifests.
- The helper has not been run here. MetaEditor is a Windows desktop application; MQL5 compile, Strategy Tester and demo-terminal verification remain mandatory before any release.

## Install / compile on Windows

1. Install desktop MetaTrader 5 and open File → Open Data Folder.
2. Copy the two `.mq5` files from `mt5/Experts/` into `MQL5/Experts/`.
3. Open each source in MetaEditor and compile with F7, or run:

```powershell
powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
```

4. Review compiler warnings and retain the generated logs and build manifests.
5. For initial EA tests, keep `InpStartEnabled=false` and `InpAllowNewEntries=false` and use a demo account.
6. Attach the collector only when local CSV market-data capture is needed.

## Release gates still required

- MetaEditor compile with zero errors and reviewed warnings.
- Strategy Tester with realistic spread, commission, swap and slippage assumptions, plus frozen out-of-sample review.
- Demo tests for netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, stop/freeze rules and concurrency.
- Independent security/risk review and explicit owner approval.
- Live trading remains disabled until all operational gates are satisfied.

No EA guarantees returns. Static Python tests do not prove compiler correctness, broker compatibility or profitability.

# MGX MT5 Demo-First Completion Tracker

**Status: NOT READY — demo validation has not been evidenced.**  
**Policy:** Stop adding research capabilities. Work only on the MT5 Expert Advisor, its safety-critical order/risk behavior, local build/test evidence, and release documentation until the demo gates below pass.

## Verified repository baseline

- Baseline main commit: `a9a3b4efc8dd10f1a1f8f80b28dae2b9699261db`.
- EA source: `mt5/Experts/MGX_Risk_Manager.mq5`.
- `MGX_EXECUTION_BUILD_ENABLED` is compile-time `false`.
- `InpStartEnabled` and `InpAllowNewEntries` default to `false`.
- `.github/workflows/mgx-mt5-ea.yml` runs Python source-contract tests on Ubuntu and packages source files. It does **not** run MetaEditor and its ZIP is **not** an EX5.
- `mt5/scripts/compile_local.ps1` is a Windows-local helper for compiling two Experts and two scripts. It has not been executed in this environment.
- No verified MetaEditor build log, EX5 manifest, Strategy Tester report, or broker demo forward-test evidence is currently recorded.
- Source-level Python tests do not establish MQL5 compiler correctness, broker behavior, strategy profitability, or production readiness.

## Scope freeze

Until G2–G4 are evidenced:
- Do not add new research engines, data gateways, autonomous agents, or strategy features.
- Do not enable live trading, connect a real account, add hosted services, paid APIs, VPS, or external account-data transfer.
- Keep the production/default build locked. Any execution-enabled build must be an explicitly separate, visibly labelled DEMO-ONLY build, with a compile-time guard and account/demo safeguards reviewed before use.
- Do not merge a change that weakens a risk limit, removes a fail-closed condition, or makes execution enabled by default.

## Gate status

| Gate | Acceptance evidence | Status |
|---|---|---|
| G0 — Source freeze and review | Exact commit, clean diff, source safety tests | Baseline identified; new work under review |
| G1 — Static/source validation | Python source-contract tests pass on exact PR head | Pending this PR's CI |
| G2 — MetaEditor compile | Windows MetaEditor log, exit code 0, exact zero-error summary, warnings reviewed, EX5 SHA-256 manifest for all four sources | NOT RUN — Windows terminal required |
| G3 — Strategy Tester | Reproducible reports for multiple symbols/timeframes; realistic spread, commission, swap and slippage; fixed test period and separate holdout | NOT RUN |
| G4 — Demo forward | Multi-day demo logs and broker history; restart/disconnect/partial-fill/requote/rejection/rollover/pause scenarios | NOT RUN |
| G5 — Order lifecycle and account-wide risk | Reconciliation after uncertain responses/restart; all relevant manual and other-EA positions included or explicitly excluded by approved policy; independent tests | NOT ACCEPTED |
| G6 — Independent audit and release | Independent risk/security review; source-to-EX5 commit linkage; checksums; release notes | NOT RUN |
| G7 — Live enablement | Separate explicit owner approval after G0–G6 | DISABLED / NOT AUTHORIZED |

## Windows operator procedure

1. Use a **broker demo account only**. Confirm the terminal title/account type and broker server before attaching the EA. Never use a real account for commissioning.
2. Keep the current safe build settings: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. First compile the locked build and preserve all logs.
3. Open PowerShell in a clean checkout of the exact reviewed commit. Run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
   ```

4. Confirm four uniquely named EX5 outputs, four MetaEditor logs and four SHA-256 manifests. Check zero errors and manually review every warning. Do not treat GitHub's source ZIP as an EX5.
5. Run Strategy Tester first with trading permissions disabled to verify initialization, data handling, indicators, risk-state behavior and audit logging. Any order-path test must use a separate DEMO-ONLY build after its guard has been reviewed.
6. For each tested symbol/timeframe, record broker, symbol specification, account currency, leverage, tick model, test dates, spread, commission, swap, slippage assumptions, initial deposit, inputs, report file and source commit.
7. Compare every EA CSV event with Strategy Tester deal/order history. Investigate every discrepancy; no unexplained mismatch is acceptable.
8. Only after G2 and G3 pass, conduct supervised demo forward testing for multiple trading days. Capture terminal Experts/Journal logs and broker order/deal history. Do not leave an unattended execution-enabled terminal running.
9. Stop immediately on duplicate order, missing/changed SL, unexpected volume, risk-limit breach, unprotected position, state corruption, uncertain order state, or unexplained broker/EA history mismatch.

## Required scenario matrix

- Order accepted and fully filled.
- Order rejected (invalid volume, stops, market closed, insufficient margin).
- Partial fill followed by completion, cancellation or residual order.
- Timeout/disconnect after request submission with response missing; restart and reconcile before any retry.
- Requote/price change and stale quote at send boundary.
- Terminal restart with open positions, pending orders and persisted risk state.
- Network loss before, during and after submission.
- Broker daily rollover and swap charging.
- Manual position and another EA's position on the same account.
- Position with missing/invalid stop loss.
- Stop-level/freeze-level restrictions and failed modify/close.
- Duplicate tick/event and repeated OnTick invocation.
- Daily-loss lock, equity drawdown lock and attempted reset.
- Multiple charts / same Magic and different Magic concurrency.
- Emergency pause and manual intervention.

For every scenario record: setup, exact source commit/build ID, account type (demo), expected result, observed result, order/deal/ticket IDs, relevant logs, pass/fail, reviewer and timestamp. Never fabricate missing evidence.

## Known source-level gaps to resolve before any live consideration

These are not solved by this tracker and must remain visible:
- Ambiguous broker outcomes and restart-time order/deal reconciliation need a durable order lifecycle state machine; a timeout must not trigger blind resubmission.
- Aggregate account risk must have an explicit policy for manual positions and other EAs, not silently ignore them.
- Costs (commission, swap, spread and slippage) need conservative pre-trade treatment and post-trade reconciliation.
- Currency exposure research modules are not a verified runtime authorization interface for MQL5. Do not pretend Python research gates authorize an EA order.
- The risk-state checksum is not cryptographic authenticity or anti-rollback protection. Do not describe it as tamper-proof.
- Embedded EMA/RSI/ATR is a baseline only. No profitability claim is permitted without out-of-sample and demo evidence.

## Evidence ledger

Append one row per actual test. Link raw reports/logs to the exact reviewed commit; redact account login, personal information and any credentials before publishing.

| Date (UTC) | Commit | Build ID / EX5 SHA-256 | Gate / scenario | Evidence link | Result | Reviewer |
|---|---|---|---|---|---|---|
| — | — | — | No terminal evidence supplied yet | — | NOT RUN | — |

## Completion rule

MGX MT5 may be called **demo-validated** only after G2, G3 and G4 have passed with reproducible evidence and G5/G6 findings are resolved or formally accepted for demo-only scope. It must not be called production-ready or live-enabled from GitHub CI, Python tests, source inspection, or a source ZIP. G7 remains disabled until separate explicit owner approval.

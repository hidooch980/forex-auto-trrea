# MGX MT5 Demo-First Completion Tracker

**Current baseline for the four-profile work — 2026-12-09.**
**Base `main`: `2d110531b7e86c02d0b372c0857632b3c213801c`.**
**Work branch: `feature/one-ea-four-account-profiles-2026-12-09`.**
**PR #200 remains Draft and unmerged. Latest source-bearing code checkpoint: `e50fdfa39bbc63681759611d4775d7944a6222f5`; subsequent commits only clarify documentation.**

## G2 — MetaEditor compile: PASS (official evidence recorded 2026-12-13)

This section supersedes the earlier "G2 NOT RUN" rows below, which are kept unchanged as historical checkpoints.

- Workflow run: GitHub Actions run `49129744684` (`MGX G2 Windows MetaEditor Compile`, `workflow_dispatch`, conclusion `success`) — https://github.com/hidooch980/forex-auto-trrea/actions/runs/49129744684
- Source: PR #252 merged to `main` at `73d4ebf177fd775ac0eaaf4d5895a501e2012b7d`, checked out with `core.autocrlf=false` (byte-exact hashes).
- Environment: Microsoft Windows Server 2025 Datacenter `10.0.26100` (build 26100, 64-bit), runner image `win25-vs2026 20261207.335.1`, `C:\Program Files\MetaTrader 5\MetaEditor64.exe` file/product version `5.0.0.6410` (MetaQuotes Language 5 Editor).
- Build ID: `20261213T154723079Z`. Driver: `mt5/scripts/compile_local.ps1`, `compile_local_exit_code=0`.
- MetaEditor 5.0.0.6410 returns process exit code `1` even on a clean compile; `compile_local.ps1` (fixed in PR #252) accepts the compile only when the MetaEditor log reports `0 errors` and `0 warnings` and the EX5 exists. All four BUILD_MANIFESTs record `error_count=0`, `warning_count=0`, `process_exit_code=1`.

| Program | Source SHA-256 (parity with `main`) | EX5 bytes | EX5 SHA-256 | Errors / warnings |
|---|---|---|---|---|
| `mt5/Experts/MGX_Risk_Manager.mq5` | `889450f90adf84f37ffd75d8d27f485f49e3deac9c5a70e25d7eb7d75069454b` | 176,300 | `ae1f7f8f857092cd2642b9a43d2e3bf1fb01bb49e0e287805b6a25e49d7060d8` | 0 / 0 |
| `mt5/Experts/MGX_TITAN_FX_Collector.mq5` | `48910b8acc5b594cad5df3ff2430503c8ae55d77d2ec1d0134b99ed27ee8119b` | 21,288 | `d9edb1f60f7624933f6f36ff1c9b457f2c99576b6978fd41da32e45402718551` | 0 / 0 |
| `mt5/Scripts/MGX_Initialize_Risk_State.mq5` | `a8bae2f00e5602b9565fe6350e4484099cf77552a78fda1947f218146748fbcb` | 17,076 | `1f6edd426ceaf1ff03a24e33092e5723254f6d64afca055f3d84791a5eb08f6b` | 0 / 0 |
| `mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5` | `80dd3fd997a1fc19e414043ede59f2076fa4763c730688f865984dc00449d452` | 21,370 | `f17c25ab2b87a6264afd06582533f60c07f61ab555f452b1df1f6e9fbfa63f9e` | 0 / 0 |

- Included header `mt5/Include/MGX_Order_Lifecycle.mqh`: `ee22eb69fdeeba69231c70bc614650901de07f88a61c651a66883080322d12d5` (recorded as `lifecycle_include_sha256`).
- Evidence bundle: `MGX_EA_G2_EX5_Official.zip` (240,307 bytes, SHA-256 `7b39b59c80638f2dbbfeb608c53c4e90a177300d5ae21bfce6de50f600056f40`) with the four EX5 files, four BUILD_MANIFESTs, four MetaEditor compile logs, `G2_environment.txt` and `compile_local_stdout.txt`.
- Execution locks unchanged in the compiled source: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`; non-`ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` accounts still return `INIT_FAILED`.
- G2 proves the source compiles with the official MetaEditor. It does not prove Strategy Tester results, broker behavior, demo validation or profitability.

### Current demo gate ledger (authoritative from this checkpoint)

| Gate | Status |
|---|---|
| G0 — Source freeze/review | PASS |
| G1 — Automated source tests | PASS (current `main` CI) |
| G2 — MetaEditor compile | **PASS** — run `49129744684`, `main` `73d4ebf1` |
| G3 — Strategy Tester | NOT RUN (load/lock smoke run on XAUUSD recorded 2026-12-13; not a G3 pass) |
| G4 — Supervised broker demo | NOT RUN |
| G5 — Order lifecycle/account risk acceptance | PARTIAL / NOT ACCEPTED |
| G6 — Independent audit/release | NOT RUN |
| G7 — Live enablement | LOCKED — DISABLED / NOT AUTHORIZED |

**Demo readiness: 3.5/7 = 50.0%** (G0 1 + G1 1 + G2 1 + G5 0.5). Status: NOT DEMO-VALIDATED until G3 and G4 pass.

### Control Center Windows test workflow

- `.github/workflows/mgx-control-center-windows.yml` runs `apps/control_center/tests` with pytest on `windows-latest` / Python 3.11, including the 15 tests that are skipped on Linux (DPAPI, Named Pipe, process-token and storage-ACL APIs).
- Linux reference on `main` (before PR #253 added one regression test): 155 collected — 140 passed, 15 skipped (Windows-only), 0 failed.
- **Windows result (2026-12-13): PASS.** GitHub Actions run `49134028014` (`workflow_dispatch` on `main` `4fa43739b6d245c3ea2d59adee48638a17dbbb48`, conclusion `success`) — https://github.com/hidooch980/forex-auto-trrea/actions/runs/49134028014 — Microsoft Windows Server 2025 Datacenter `10.0.26100`, runner image `win25-vs2026 20261207.335.1`, Python 3.11.9, pytest 9.2.0, cryptography 46.0.7: 156 collected — **153 passed, 3 skipped, 0 failed** (42 subtests passed). The 3 skips are the non-Windows fail-closed checks (`test_windows_dpapi_key_store.py:32`, `test_windows_named_pipe_server.py:19`, `test_windows_storage_acl.py:71`). Windows-API files: DPAPI 3 passed, Named Pipe 8 passed, peer identity 7 passed, storage ACL 7 passed; `test_signed_updates.py` (cryptography) 19 passed. The `push` run `49133981428` on the same commit also succeeded.
- The first Windows run (`49133505410`) exposed a real defect: `test_auth.py::test_missing_auth_database_after_restart_fails_without_recreation` failed with `PermissionError [WinError 32]` because `backend/auth.py` used `sqlite3.Connection` as a context manager, which never closes the handle. PR #253 fixed it (connections now close on context exit) and added `test_connection_context_closes_handle`.
- A Windows Control Center pass is supporting evidence for the desktop/IPC layer only. It is not the G5 acceptance evidence (intent-to-broker lifecycle, broker reconciliation, account policy, fault injection), so G5 stays PARTIAL / NOT ACCEPTED.

## Broker identity and rule-update addendum

- EA reads local MT5 `ACCOUNT_COMPANY` and `ACCOUNT_SERVER` strings. They identify broker/terminal metadata only; they do not prove a prop-firm brand, product, or phase.
- Exact owner-reviewed alias matching and offline rule-document change detection are implemented in `mgx/prop_firm_identity.py`; no fuzzy matching or company-name guessing.
- Changed official-document snapshot => `UPDATE_DETECTED`, pending owner review. Wrong/unverified firm, product, phase, or source domain => `RULE_UNVERIFIED`.
- No remote polling, web scraping, external API, account-data egress, or automatic rule activation is implemented. An official document must first be imported as a candidate snapshot.
- Every identity/rule assessment retains `execution_allowed=false`; the three EA execution locks remain false.
- This addendum does not change demo readiness: **2.5/7 = 35.7%**.

## Four-profile change checkpoint

- The user-provided historical baseline `4935da4` is not the current main head. The actual main head was refreshed to `2d110531b7e86c02d0b372c0857632b3c213801c`; no open PRs existed at task start. The implementation is isolated in PR #200, Draft only.
- One EA core is retained. The single EA has a DEMO-default profile selector and reads `ACCOUNT_TRADE_MODE`; unknown modes, DEMO-on-non-DEMO mismatch, and all non-DEMO profiles block new entries.
- The Python account-survival model adds explicit DEMO, PROP_CHALLENGE, PROP_FUNDED and PERSONAL_REAL profile metadata. Legacy REAL/PROP behavior remains the default when no new profile ID is set.
- DEMO assessment returns `status=VALIDATION_ONLY`, `validation_eligible=true` only when typed terminal evidence matches the exact account ID and observed DEMO trade mode. `validation_eligible` means eligible to proceed through validation gates only; it is not permission to run the EA or submit an order. `execution_allowed=false` is unconditional for this profile in this stage. PROP_CHALLENGE and PROP_FUNDED require distinct phase-bound `PropRuleSet` records and remain blocked. PERSONAL_REAL requires an account-pinned owner `AccountLimitPolicy` and remains blocked.
- FTMO example percentages/targets/day counts are not used as generic prop defaults. No company/product rule was inferred.
- Existing retail-hedging-only restriction and EA risk defaults are unchanged. No broker adapter, order, feed, paid API, VPS, account-data egress or strategy change was added.
- The three execution locks remain false. Python and source-contract CI do not prove MetaEditor compilation or terminal behavior.

## Demo gate ledger — unchanged

| Gate | Current status | Evidence required |
|---|---|---|
| G0 — Source freeze/review | PASS for the reviewed source checkpoint | Exact reviewed commit and safety-lock inspection |
| G1 — Automated source tests | PASS on source-bearing PR #200 head `e50fdfa39bbc63681759611d4775d7944a6222f5`: Python `48308165037`, MT5 source validation `48308165016`, registry `48308165133`, broker intelligence `48308165134` — all successful. The later documentation-only branch head has no workflow runs returned (NOT TRIGGERED). | Exact source-head GitHub CI only; no terminal/compiler proof |
| G2 — MetaEditor compile | NOT RUN | Windows MetaEditor build/version, exit code 0, compiler logs and EX5 hashes |
| G3 — Strategy Tester | NOT RUN | Reproducible reports, realistic costs and frozen holdout |
| G4 — Supervised broker demo | NOT RUN | Multi-day demo logs, broker order/deal reconciliation and fault scenarios |
| G5 — Order lifecycle/account risk acceptance | PARTIAL / NOT ACCEPTED | Full intent-to-broker lifecycle, account policy and fault-injection proof |
| G6 — Independent audit/release | NOT RUN | Independent reviewer and source-to-EX5 provenance |
| G7 — Live enablement | DISABLED / NOT AUTHORIZED | Separate explicit approval after G0–G6 |

**Demo readiness remains 2.5/7 = 35.7% (2.5/7).** Profile model/source changes, exact-head CI and Python tests do not increase the score. No MetaEditor compile, Strategy Tester, or broker demo execution is evidenced.

### Exact PR #200 CI evidence

- Python checks run `48308165037`: 1,116 unittest cases passed; 69 pytest cases passed; no unexpected failures reported in the successful workflow.
- MT5 source-validation run `48308165016`: 193 tests completed, `OK (expected failures=1)` — 192 ordinary passes and one expected failure; zero unexpected failures.
- Registry run `48308165133`: successful; the run log includes the 1,116-case suite.
- Broker-intelligence run `48308165134`: successful; the run log includes the 1,116-case suite.
- These are GitHub-hosted tests on exact source-bearing PR head `e50fdfa39bbc63681759611d4775d7944a6222f5`. Subsequent PR #200 commits are documentation-only and have no corresponding workflow runs. They do not prove MQL5 compilation or terminal behavior.
- EA profile behavioral validation is **not available in this CI**: the MQL5 source tests assert source contracts/text. The Python account-profile model does have behavioral tests for valid DEMO evidence, missing/mismatched evidence, `VALIDATION_ONLY` + `validation_eligible=true` + `execution_allowed=false`, and blocking on mode mismatch. Actual EA account detection remains pending G2/G4.

## Execution and cost locks

- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`
- No live/demo orders, broker credentials, paid data feed, hosting, VPS, external API polling, or new recurring cost were used.
- G7 remains disabled and unauthorized.

---


**Authoritative checkpoint — 2026-12-09, main at `9e89385477f726992307779f9a9093200bec6bc7`.**
**Status: NOT DEMO-VALIDATED.** This header supersedes older PR snapshots and baseline statements retained below for historical context.

## Current repository and evidence status

- PRs #190, #192, #193, #194, #195, #196, #197 and #198 are merged. PRs #189 and #191 were superseded and closed without merging; their replacement changes were preserved in #192 and #193.
- Latest main commit: `9e89385477f726992307779f9a9093200bec6bc7` (PR #198 merge).
- PR #198 checks recorded on the PR head: Python tests and MT5 source validation PASS. This is GitHub CI/static-source evidence only; do not infer Windows MetaEditor or terminal execution.
- PR #199 was merged as `1ae5e11b4d47e1e85ecea0b9ed1cba7a25a18745`. It makes DQ-03/04/06 evidence mandatory at the persisted ranking boundary, adds typed DQ evidence contexts, closes the unverified-coverage acceptance gap, and persists the exact evidence inputs for audit replay. All four PR checks passed on head `b99562e2096291006d9c67ac640efa09130716c0`; post-merge `main` checks are running and must be confirmed separately.
- The central `MGXIntegratedStore.rank_and_persist_research_opportunities` boundary now requires one DQ evidence context per opportunity. The technical Account Survival → ranking path requires the same evidence context.
- The earlier tracker statements below that PR #189 is still open, main is at `328689e`, or that PR #192/#193 have not merged are historical snapshots, not current repository state.

## Demo gate ledger (unchanged)

| Gate | Current status | Evidence required |
|---|---|---|
| G0 — Source freeze/review | PASS for the reviewed mainline checkpoint | Exact reviewed commit and safety-lock inspection |
| G1 — Automated source tests | PASS on recorded merged PR checkpoints; PR #199 pending | Green PR CI on exact head SHA |
| G2 — MetaEditor compile | NOT RUN | Windows MetaEditor build/version, exit code 0, compiler logs and EX5 hashes |
| G3 — Strategy Tester | NOT RUN | Reproducible reports, realistic costs and frozen holdout |
| G4 — Supervised broker demo | NOT RUN | Multi-day demo logs, broker order/deal reconciliation and fault scenarios |
| G5 — Order lifecycle/account risk acceptance | PARTIAL / NOT ACCEPTED | Full intent-to-broker lifecycle, account policy and fault-injection proof |
| G6 — Independent audit/release | NOT RUN | Independent reviewer and source-to-EX5 provenance |
| G7 — Live enablement | DISABLED / NOT AUTHORIZED | Separate explicit approval after G0–G6 |

**Demo readiness remains 2.5/7 = 35.7%.** PR merges, Python tests, static MQL5 validation, and DQ research gates do not increase the score. No MetaEditor compile, Strategy Tester, or broker demo execution has been evidenced.

## Execution and cost locks

- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`
- No live/demo orders, broker credentials, paid data feed, hosting, VPS, external API polling, or new recurring cost were used by the GitHub-only work.
- No source may claim a broker is connected, a publisher calendar is complete, or a schedule is verified solely because a URL, source ID, local hash, or operator-entered manifest exists.

## PR #199 DQ integration boundaries

- DQ-03 now requires explicit review metadata for broker schedule and holiday evidence. An unreviewed manifest remains `COVERAGE_UNKNOWN` / `INSUFFICIENT_DATA`; only a reviewed schedule that is currently closed yields `NO_TRADE`.
- DQ-04 requires a manually matched publisher snapshot. The hash proves exact imported-byte identity, not publisher authenticity or completeness.
- DQ-06 requires an exact venue/market/broker-symbol match to an ACTIVE canonical instrument and reviewed currencies. No suffix/prefix guessing is permitted.
- The persisted ranking boundary requires one DQ evidence context per opportunity and persists the exact evidence inputs and statuses in the audit event.
- Test fixtures are synthetic test data only. They are not broker/publisher evidence and do not close operational DQ gates.
- PR #199 must not be merged unless all required Python, registry, broker-intelligence and MT5 source-validation checks pass.

## External Windows/MT5 work still required

1. Checkout the exact reviewed main commit on the Windows machine.
2. Keep compile-time and default entry locks false for the baseline safety build.
3. Compile using `mt5/scripts/compile_local.ps1`; preserve MetaEditor version/build, logs, exit codes, warnings, EX5 outputs and SHA-256 manifests.
4. Run Strategy Tester with explicit symbol specifications, spreads, commissions, swap, slippage and frozen holdout periods.
5. Conduct supervised demo-only testing for accepted/rejected/partial/late fills, timeouts, restarts, disconnects, cancellations, rollovers, manual positions and emergency pause.
6. Reconcile every terminal CSV event against broker order/deal history. Any unexplained mismatch is a failure.
7. Obtain an independent review before considering any separate authorization decision.

---


**Current status: NOT DEMO-VALIDATED — Windows MetaTrader evidence is still missing.**  
**Scope freeze:** No new research engines, strategy features, hosted services, paid APIs, VPS, or account-data transfer until the EA passes the local compile, Strategy Tester, and supervised demo gates.

## Historical baseline — PR #189 source snapshot (superseded)

- PR #189 is OPEN, Draft and unmerged; base `main` is `328689e34e9f08a0a7cd5634d835623264a082a0`; branch `mgx/mql5-durable-intent-journal`. Latest source/test commit: `55c4b3e651a5f90cb5df10de81837ee3a1f82c37`.
- Four GitHub Actions workflows passed on that exact source/test commit:
  - Python checks: run `48277354929` — PASS.
  - MT5 EA source validation: run `48277354903` — PASS (static source validation, not MetaEditor).
  - Broker Intelligence: run `48277354911` — PASS.
  - Registry: run `48277355070` — PASS.
- Full-fill ordering correction: synchronous `TRADE_RETCODE_DONE` is recorded as `ACCEPTED_WORKING`; the EA waits for durable `DEAL_ADD`, Deal-ledger append and cumulative fill reconciliation before `FILLED`.
- Late-fill race correction: `CANCEL_PENDING` now accepts additional partial-fill progress. After broker cancellation is confirmed, `CANCELLED_PARTIAL` can accept a late cumulative-fill update or advance to `FILLED` if the final Deal completes requested volume. The state remains unresolved/locked throughout; the late Deal cannot reopen entry permission. Python behavioral and MQL5 source-contract tests cover this ordering.
- This race handling is motivated by the official [MQL5 OnTradeTransaction documentation](https://www.mql5.com/en/docs/event_handlers/ontradetransaction), which states that the arrival order of trade-transaction notifications is not guaranteed.
- Other lifecycle protections remain source-only: intent/outcome SHA-256 chain; idempotent Deal ledger; cumulative partial-fill reconstruction; residual-order cancellation with broker-history confirmation; unique `DEAL_POSITION_ID` correlation for manual/external exits; conservative Hedging close proof. Missed cancellation confirmation across restart remains fail-closed/manual reconciliation.
- Important integrity boundary: local SHA-256 chaining is tamper-evident for changed/interior-reordered records, not anti-rollback proof. Valid suffix deletion and whole-file rollback/replacement remain undetectable without an independent monotonic trust anchor.
- Gate ledger (sole authoritative score): G0 PASS; G1 PASS on this tested source/test commit; G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo readiness remains **2.5/7 = 35.7%**. Source changes and CI do not increase the score.
- Execution locks remain false: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. Netting/Exchange remains rejected. No demo/live order was submitted.
- G2 MetaEditor compile, G3 Strategy Tester, G4 supervised broker demo/reconciliation and G6 independent audit still require external Windows/MT5/broker/reviewer evidence. PR must remain Draft and unmerged.
## Exact repository baseline

- Main commit audited: `328689e34e9f08a0a7cd5634d835623264a082a0` (2026-12-09).
- EA under test: `mt5/Experts/MGX_Risk_Manager.mq5`.
- Compile-time execution lock: `MGX_EXECUTION_BUILD_ENABLED=false`.
- Defaults: `InpStartEnabled=false`, `InpAllowNewEntries=false`.
- Latest MQL5 source-code commit: `441643f6c7b24c98988965c2220957a9910c6228` (idempotent, hash-chained Deal evidence ledger and historical-order comment fallback). Latest test commit: `bd9dca7323406e1ac811ef55693acc00ad9d3fc1`.
  - Python checks run `48208540029`: PASS.
  - MT5 source validation run `48208540165`: PASS.
  - Broker intelligence tests run `48208540206`: PASS.
  - Registry tests run `48208540007`: PASS.
- These Ubuntu workflows run Python/static source-contract tests and package source. They do not execute MetaEditor, produce a compiled EX5, run Strategy Tester, or connect to a broker.
- No verified MetaEditor build log, EX5 SHA-256 manifest, Strategy Tester report, or broker demo forward-test evidence is recorded.

## Implemented source protections — not yet terminal-validated

- PR182: ambiguous accepted/unresolved broker outcomes persist an account/Magic-scoped fail-closed latch; no blind retry.
- PR183: startup scans active orders, positions, historical orders and deals using the correlation comment. A match is evidence only; no match is inconclusive. The latch is never automatically cleared; operator review is required.
- PR184: pre-trade risk estimate includes adverse entry/stop slippage, configured round-turn commission/fees and a swap reserve. Entry is blocked unless the operator explicitly verifies the cost assumptions. Values are manually configured, not discovered from the broker.
- PR185: risk snapshot schema V3 uses SHA-256 checksum and retains V1/V2 compatibility. SHA-256 here is an unkeyed checksum, not a digital signature, HMAC, independent trust anchor, or anti-rollback guarantee.
- Aggregate open stop-risk inspects all account positions, including manual and other-EA positions. However, the total-position count limit (`InpMaxTotalPositions`) counts only positions carrying this EA's Magic Number across symbols; daily trade count is also Magic-scoped. Therefore, the aggregate stop-risk guard is account-wide, but the position-count/trade-count limits are not full-account limits. Position management remains scoped to this EA's Magic Number when `InpManageOnlyThisMagic=true`.
- Python currency exposure/concentration modules are advisory research components; they are not an EA runtime authorization gate.

## Gate status

| Gate | Required evidence | Current status |
|---|---|---|
| G0 — Source freeze/review | Exact base commit and reviewed PR diff, execution lock unchanged | PASS for reviewed PR scope |
| G1 — Automated source tests | PR-head Python checks and MT5 source-contract workflow | PASS on PR head above |
| G2 — MetaEditor compile | Windows MetaEditor version/build, exit code 0, zero errors, reviewed warnings, four EX5 outputs and SHA-256 manifests | NOT RUN — Windows terminal required |
| G3 — Strategy Tester | Reproducible multi-symbol/timeframe reports, realistic spread/commission/swap/slippage, fixed in-sample and frozen out-of-sample periods | NOT RUN |
| G4 — Supervised demo forward | Multiple trading days, terminal logs and broker history; restart/disconnect/partial-fill/requote/rejection/rollover/pause scenarios | NOT RUN |
| G5 — Order lifecycle/account risk | Durable intent-to-terminal lifecycle state machine, broker reconciliation, account policy, and fault-injection evidence | PARTIAL SOURCE SAFEGUARDS; NOT ACCEPTED |
| G6 — Independent audit/release | Independent risk/security review and source-to-EX5 provenance | NOT RUN |
| G7 — Live enablement | Separate explicit owner approval after all preceding gates | DISABLED / NOT AUTHORIZED |

## Critical limitations still open

1. **MQL5 now has a local append-only intent/outcome journal.** The EA records a unique intent before a broker submission, then persists accepted, partial, rejected, or unknown outcomes; startup validates sequence and account/server/symbol/timeframe identity and locks unresolved records. This journal currently has no per-record cryptographic hash, no complete deal-to-position close lifecycle, and no independent anti-rollback anchor. Broker comment preservation and history availability remain broker-specific and untested. The Python reference model is separate and does not prove MQL5 runtime behavior.
2. **No MetaEditor compiler evidence.** Static Python tests cannot detect all MQL5 compiler errors or warnings.
3. **No Strategy Tester or demo evidence.** The embedded EMA/RSI/ATR logic is a baseline only; no profitability claim is justified.
4. **Costs require operator verification.** Commission/fees, swap reserve and slippage assumptions are manual. If not verified, new entries must remain blocked.
5. **Account policy is intentionally split.** Aggregate open stop-risk includes all account positions. Total-position count, daily trade count and position management are Magic-scoped. Validate this behavior on the target account.
6. **Risk snapshot integrity has limits.** V3 SHA-256 detects accidental/tampered payload changes when compared with the stored digest, but without a secret key or external monotonic anchor it does not prevent an attacker from replacing both data and digest or rolling back an older valid file.
7. **Research integration is not execution authorization.** MIEDS, GFIMAC, OMNIBRAIN and Python currency-exposure modules are not runtime gates inside this EA.

## Windows-only test sequence

1. Use a broker **demo account only**. Verify terminal title, broker server and account type before attaching any EA.
2. Checkout the exact reviewed main commit. Keep the compile-time lock and both entry defaults false.
3. Run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
   ```
4. Preserve all four compiler logs, MetaEditor version/build, exit codes, exact zero-error summaries, warnings, EX5 files and SHA-256 manifests. The script compiles two Experts and two risk-state scripts.
5. Run locked-build initialization/data/risk-state/audit checks in Strategy Tester. Do not treat this locked build as an order-execution test.
6. Before any order-path test, require a separately reviewed and explicitly labelled DEMO-ONLY build. Do not change the mainline lock or authorize live execution.
7. Test multiple symbols and timeframes. Record broker symbol specifications, account currency, leverage, tick model, test dates, spread, commission, swap, slippage assumptions, deposit, inputs, report path and source commit.
8. Keep a frozen holdout period untouched during parameter selection. Report drawdown, trade count, expectancy after costs and sensitivity; do not infer profitability from Strategy Arena alone.
9. Compare every EA CSV event with Strategy Tester and broker order/deal history. Any unexplained mismatch is a fail.
10. Only after compile and Strategy Tester gates pass, run supervised multi-day demo forward testing. Capture Experts/Journal logs and broker history. Do not leave an execution-enabled terminal unattended.

## Required fault-injection/scenario matrix

- Accepted and fully filled order.
- Definitive rejection: invalid volume/stops, market closed, insufficient margin.
- Partial fill with completion, cancellation or residual order.
- Timeout/disconnect after submission with response missing; restart and reconcile without retry.
- Requote, price change and stale quote at send boundary.
- Restart with open positions, pending orders and persisted risk state.
- Network loss before, during and after submission.
- Broker rollover and swap charging.
- Manual and other-EA positions on the same account.
- Missing/invalid stop loss; stop-level/freeze-level rejection; failed modify/close.
- Duplicate tick/event and repeated OnTick.
- Daily-loss lock, lifetime drawdown lock and attempted reset.
- Multiple charts with same and different Magic Numbers.
- Emergency pause and manual intervention.
- Corrupt, missing, replaced and older risk-state snapshots; Global Variable expiry and restart recovery.

For each scenario record setup, exact source commit/build ID, demo account type, expected/observed result, order/deal/ticket IDs, raw logs, pass/fail, reviewer and timestamp. Never fabricate missing evidence.

## Evidence ledger

| Date UTC | Commit | Gate/scenario | Evidence | Result |
|---|---|---|---|---|
| 2026-12-09 | `f5a779f5c381958921cd405e34208c1d3db41c45` | Python checks, run 48208540029 | [GitHub Actions](https://github.com/hidooch980/forex-auto-trrea/actions/runs/48208540029) | PASS |
| 2026-12-09 | `f5a779f5c381958921cd405e34208c1d3db41c45` | MT5 source validation, run 48208540165 | [GitHub Actions](https://github.com/hidooch980/forex-auto-trrea/actions/runs/48208540165) | PASS |
| — | — | MetaEditor / Strategy Tester / broker demo | No terminal evidence supplied | NOT RUN |

## Completion rule

MGX may be called **demo-validated** only after G2, G3 and G4 pass with reproducible evidence and G5/G6 findings are resolved or formally accepted for demo-only scope. GitHub CI, source inspection and source ZIPs cannot establish MQL5 compiler correctness, broker compatibility, demo validation or profitability. G7 remains disabled unless separately approved by the owner.


## Latest evidence snapshot — 2026-12-09

See [MGX Demo Readiness Audit](MGX_DEMO_READINESS_AUDIT_2026-12-09.md) for the audited PR head, exact CI run IDs, gate-by-gate evidence, blockers and next actions.

- Latest fully green PR evidence snapshot: commit `bd9dca7323406e1ac811ef55693acc00ad9d3fc1`; Python `48251408330`, MT5 source validation `48251408220`, broker intelligence `48251408256`, registry `48251408269` — all PASS.
- PR #189 remains Draft and unmerged.
- Correct gate count: G0–G7 is eight gates. Demo-readiness scoring covers G0–G6 (seven gates); G7 is separate live authorization.
- Indicative demo-gate score: 2.5 / 7 = 35.7%. This is not a formal repository-wide progress percentage.
- No MetaEditor, Strategy Tester or broker demo evidence has been supplied. Operational readiness remains at the last historical estimate of 12% until terminal evidence is independently recorded.
- Execution flags remain disabled.


## Latest PR #189 evidence — 2026-12-09

- EA source-code head: `df052a4e06283302eb90d4adc0083e68c102120f`.
- Latest PR evidence snapshot `4924536c9935239bda992d2b65ac6d3e65dd1fbb` passed all four workflows: Python `48209040556`, MT5 source validation `48209040492`, broker intelligence `48209040480`, registry `48209040451`. The tracker-test correction was validated by this snapshot; the latest documentation-only snapshot `330b5725c8727ef8c987bd869ec3bfffcc0c1079` also passed all four workflows.
- The lifecycle lock-contract tests passed on `df052a4`. A separate evidence-tracker test had stale hard-coded CI identifiers; its assertions were updated to the current base commit and run IDs in `383f75a`.
- `FILLED` is now non-terminal in the MQL5 journal state model. This prevents a filled order from releasing the unresolved lock while a position may still be open.
- This correction does **not** implement deal-to-position mapping, deal-ticket deduplication, cumulative partial-fill reconciliation, or proof-based `CLOSED` transitions. G5 remains PARTIAL and the demo score remains 35.7% (2.5/7).
- PR #189 remains Draft and unmerged; execution flags remain disabled. No MetaEditor, Strategy Tester, or broker-demo evidence has been produced.


## Latest lifecycle hardening — 2026-12-09

- Added a terminal-local Deal evidence CSV, scoped by account, Magic Number and symbol (not timeframe, so charts on different timeframes share the same deduplication ledger).
- Each Deal record includes deal ticket, order ticket, DEAL_POSITION_ID, entry type, volume, symbol, Magic, deal comment, resolved intent ID and event time.
- The ledger is append-only and idempotent by deal ticket. Exact replays are accepted; conflicting replays, partial/corrupt rows, broken sequence numbers or SHA-256 chain mismatches fail closed.
- The hash chain starts at GENESIS and uses the existing SHA-256 helper. It detects local record alteration/sequence breaks, but it has no independent monotonic anchor and therefore does not prevent replacement of the entire ledger with a recomputed chain or rollback to an older copy.
- OnTradeTransaction first resolves the intent using the deal comment, then falls back to the historical order comment via trans.order. Unmapped Deal evidence is recorded with an empty intent ID, emits DEAL_INTENT_UNMAPPED, and marks the EA state unhealthy.
- New static contract tests cover Deal-position evidence, idempotent replay, hash-chain validation, order-ticket fallback and the continued execution lock.
- Latest PR-head CI: Python 48251408330 PASS; MT5 source validation 48251408220 PASS; broker intelligence 48251408256 PASS; registry 48251408269 PASS.
- **New source-level partial-fill handling:** after a unique Deal is durably recorded, the EA rebuilds cumulative `DEAL_ENTRY_IN` volume for that intent from the hash-chain-validated ledger and persists monotonic `PARTIALLY_FILLED` / `FILLED` progress in the lifecycle journal. Duplicate Deal callbacks do not add volume twice; volume regression or overfill fails closed. `DEAL_ENTRY_INOUT` is explicitly excluded because a netting reversal needs separate position reconciliation. This is static-source logic only; no MetaEditor or broker test has validated it.
- **New source-level Hedging close proof:** the EA now attempts `CLOSED` only for a correlated exit/close-by Deal after validating the entire Deal-ledger hash chain, collecting all position identifiers linked to the intent, selecting each position's history with `HistorySelectByPosition`, reconciling opening volume against `OUT`/`OUT_BY` volume, confirming no live position remains for each identifier, and conservatively blocking while any pending order for this symbol/Magic exists. Netting `INOUT` remains blocked, and this EA still rejects non-Hedging account modes at initialization. Uncorrelated/manual close events cannot release the intent automatically. This remains source-level logic pending terminal validation.
- **Historical snapshot — superseded by the later lifecycle-hardening section below:** residual-order cancellation and unique manual/external close correlation were subsequently added at source level. They remain unverified in a live MT5 terminal; cancellation-event recovery across restart remains fail-closed/manual-reconciliation territory. No independent anti-rollback anchor exists.
- The Deal evidence ledger is not proof of position closure. FILLED remains non-terminal and the unresolved lock is not released automatically.
- G5 remains PARTIAL. Demo readiness remains 2.5/7 = 35.7%; source changes and CI do not earn terminal gate credit.


## Latest position-close proof source update — 2026-12-09

- Added a conservative Hedging-only proof function. It rejects missing/corrupt Deal evidence, invalid hash chain, missing position IDs, failed position-history selection, invalid volume data, non-zero residual volume, any live matching position, or any active pending order for the same symbol/Magic.
- It reconciles `DEAL_ENTRY_IN` against `DEAL_ENTRY_OUT` and `DEAL_ENTRY_OUT_BY`; `DEAL_ENTRY_INOUT` is a hard failure. It does not infer closure from a single closing Deal.
- `CLOSED` is appended only after proof and only if the journal state machine accepts the transition. A failed proof leaves the intent unresolved and locked.
- The build continues to reject Netting/Exchange accounts at initialization. This is not a general Netting implementation.
- Static contract tests were added. Latest PR-head workflow run IDs: Python 48258482114; MT5 source validation 48258482025; Broker Intelligence 48258482019; Registry 48258482208. Results pending at the time of this tracker update.
- No MetaEditor compile, Strategy Tester, supervised broker demo, or independent anti-rollback anchor has been produced. Demo readiness remains 2.5/7 = 35.7% until independent gate evidence exists.


## Final CI evidence — position-close proof source/test commit

- Source/test commit `74c2bd797b71cacda6b056bca83873c32e4598cc` passed all four PR workflows:
  - Python checks `48258601812` — PASS (58 workflow steps).
  - MT5 EA source validation `48258601667` — PASS.
  - Broker intelligence `48258601750` — PASS.
  - Registry tests `48258601901` — PASS.
- An earlier iteration failed three source-contract assertions because close-event handling had been placed directly inside `OnTradeTransaction`. The close-proof logic was refactored into `ProcessIntentCloseEvidence`; the callback contract was restored, the tests were updated to require proof-gated `CLOSED`, and the four workflows above passed on the revised source/test commit.
- CI is source/static/Python evidence only. It is not MetaEditor compilation, Strategy Tester, broker demo, or independent audit.
- PR #189 remains Draft and unmerged; `main` remains unchanged; execution remains disabled.
- Demo readiness remains 2.5/7 = 35.7%. G2, G3, G4 and G6 still have no qualifying terminal evidence.


## Canonical audit update — 2026-12-09 12:39 UTC+03:30

Historical snapshot — superseded by the **Current verified PR #189 snapshot** at the top of this tracker. The tracker remains the single authoritative source for G0–G7 gate status and demo score; this dated block is retained only as an audit trail.

- Verified `main`: `328689e34e9f08a0a7cd5634d835623264a082a0`.
- Verified PR #189: open, Draft, base `main`, head branch `mgx/mql5-durable-intent-journal`, head `ac0a2ac682a9edac47207502e80d89cdf03e1915`.
- Five check runs on the current PR head completed successfully: `tests`, `source-validation`, `broker-intelligence-tests`, `registry-tests`, plus the second `tests` run. These are GitHub CI/source evidence only; they are not MetaEditor, Strategy Tester, or broker demo evidence.
- Historical finding — superseded by the later intent-journal integrity change recorded immediately below: `MGX_Order_Lifecycle.mqh` now has a per-record SHA-256 chain. It remains source-only and has no independent monotonic anti-rollback anchor.
- The Deal ledger's local hash chain has no independent monotonic trust anchor. It detects changed/reordered interior records and malformed rows when the chain is checked, but cannot prove that a valid suffix was not deleted or that the whole file was not rolled back/replaced with an older valid copy.
- Partial-fill cumulative volume, residual-order cancellation requests with broker-history confirmation, unique position-ID mapping for manual/external exits, and conservative Hedging close proof exist at source level. These are not terminal-validated; missed cancellation events across restart remain fail-closed for manual reconciliation. Do not interpret source implementation as broker-verified.
- G0 PASS (review scope); G1 PASS (current CI); G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%; source changes and CI do not change this score.
- Execution remains locked: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. Netting/Exchange accounts remain rejected.
- No Windows MetaEditor/MT5 terminal is available in this work session. Compile, Strategy Tester, supervised broker demo and broker-history reconciliation have not been run.


## Current implementation snapshot — after intent-journal integrity change

- Current PR #189 head at this snapshot: `d9b6953c81589e8293e0c0dc42c8df4d651537f7`; `main` remains `328689e34e9f08a0a7cd5634d835623264a082a0`.
- `mt5/Include/MGX_Order_Lifecycle.mqh` now writes a per-record SHA-256 chain: each record includes the previous hash and calculated hash; startup recomputes and checks the chain, sequence, scope identity, required fields and all persisted CSV columns. This is a source change only and has not been MetaEditor-compiled.
- Legacy intent-journal files without the two hash columns will fail validation and require explicit manual preservation/reconciliation; the EA must not silently migrate or discard them.
- The local journal still has no independent monotonic trust anchor. A valid suffix deletion or rollback/replacement of the whole journal with an older valid copy cannot be detected from the journal alone. This is a documented residual limitation; the hash chain is tamper-evident for changed/reordered/interior-deleted records, not anti-rollback proof.
- Added behavioral tests in `mt5/tests/test_order_lifecycle_behavioral.py` against `mgx/order_lifecycle.py`: incomplete row, changed field, reorder, duplicate row, partial-fill/cancelled-partial lock, unavailable history, and restart recovery. Tail deletion is marked expected-failure to make the no-anchor limitation visible rather than claim protection.
- Historical CI note — the earlier source-contract assertion failure was corrected. The current PR-head CI state is recorded in the authoritative snapshot at the top of this tracker; do not use this older statement to infer current CI status.
- Historical snapshot — superseded by the later 12-case lifecycle behavioral checkpoint: close-by (`OUT_BY`), partial-close reconciliation, unavailable history, pending/live-position guards and restart recovery are represented in the reference-model tests. EA residual-order cancellation and manual/external close correlation are source-level implementations, not MT5 runtime-verified behavior.
- Canonical gate ledger remains: G0 PASS; G1 PASS only when current-head CI is confirmed; G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%; source changes do not increase it.
- Execution flags remain false. Hedging-only restriction remains; Netting/Exchange remains rejected. No Windows MetaEditor/MT5 terminal is available in this work session, so compile, Strategy Tester, broker demo and broker-history reconciliation have not been run.


## Verified source/test checkpoint — 2026-12-09

- Tested source/test commit: `6c9288f7c69a37ca8af525cef49ffb1cae3b7cfb`. At the time of this checkpoint, `main` remained `328689e34e9f08a0a7cd5634d835623264a082a0`; PR #189 remained open, Draft and unmerged.
- All four GitHub workflows passed for this source/test checkpoint:
  - Python checks run `48270445165` — PASS.
  - MT5 EA source validation run `48270444994` — PASS.
  - Broker Intelligence run `48270444880` — PASS.
  - Registry run `48270444835` — PASS.
- Python CI executed 33 test suites / 1,674 test cases: 1,673 passed, 0 unexpected failures, and 1 expected failure. The expected failure is the valid-tail-deletion case, which demonstrates that a local hash chain without an independent monotonic anchor cannot detect truncation of a valid suffix. The dedicated lifecycle behavioral module contains 12 tests.
- Source changes since the prior checkpoint: intent/outcome SHA-256 chain; durable order-ticket retention; partial-fill residual-order cancellation request with durable `CANCEL_PENDING` and broker-history-confirmed `CANCELLED_PARTIAL`; duplicate cancellation confirmation suppression; unique position-ID mapping for manual/external exit Deals; Hedging close-proof reference-model cases for `OUT_BY`, partial closes, history unavailable, live positions, pending orders and `INOUT` rejection.
- These are CI and Python reference-model results. The MQL5 changes have **not** been compiled in MetaEditor or exercised in a terminal. Static source validation is not proof of MQL5 compiler acceptance or actual broker transaction ordering.
- Residual source/terminal findings: no independent anti-rollback anchor; valid-tail deletion and whole-file rollback remain undetectable; broker residual-order cancellation event ordering and restart recovery remain terminal-unverified; manual/external close correlation is source-level only; full broker-history reconciliation and independent review remain outstanding.
- Gate ledger (authoritative here only): G0 PASS; G1 PASS (current tested source/test checkpoint); G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%. No source or CI credit is added to the score.
- Execution remains disabled in both `main` and the PR source: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. Netting/Exchange remains rejected.


## Current repository checkpoint — 2026-12-09 (post-merge)

- Current main includes merged PR #190 (source catalog/offline intake), PR #192 (rebased replacement for #189: durable MT5 order-intent/outcome journal), and PR #193 (rebased replacement for #191: broker-scoped OHLC schema v2 and offline data-quality safeguards).
- Superseded original PRs #189 and #191 were closed unmerged after their changes were transplanted onto branches based on the then-current main; this avoided squash-history divergence. No direct push to main was used.
- PR #192 CI at head f16e2a2865d85930ff67fd30990f764296041ac2: Python checks PASS (1,019 unittest cases plus 69 pytest cases); Registry Tests PASS; Broker Intelligence Tests PASS; MT5 EA Source Validation PASS.
- PR #193 CI at head e00abb0a5462df7a9cc11d314f1871c77eb94eb9: Python checks PASS (1,050 unittest cases plus 69 pytest cases); Registry Tests PASS; Broker Intelligence Tests PASS; MT5 EA Source Validation PASS. The added CFTC future-date and news provenance regression tests are included in this Python suite.
- These results are GitHub-hosted CI evidence only. They do not prove MetaEditor compilation, MT5 terminal runtime, broker server-time/DST reconciliation, Strategy Tester results, or demo-account execution.
- Remaining data-quality evidence gaps: DQ-03 operator-defined expected coverage/session/holiday windows; DQ-04 publisher snapshot/version and calendar completeness evidence; DQ-06 canonical currency/symbol registry; DQ-08 exact CFTC BPR percentage methodology/rounding specification. DQ-01/DQ-02 still require terminal/server and DST operator verification. Source records remain unverified until reviewed.
- Execution remains locked: MGX_EXECUTION_BUILD_ENABLED=false, InpStartEnabled=false, InpAllowNewEntries=false. Netting/Exchange remains rejected; no live orders or broker credentials were used.
- Gate ledger remains: G0 PASS; G1 PASS for the stated CI checkpoints; G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%; merges and source-level tests do not increase the score.


## DQ evidence-contract follow-up — 2026-12-09

- The post-merge baseline is `main` commit `4935da4a2be647228518e9825801a9ee2c50db10`; the older historical snapshots above are retained as history and must not be read as current PR state.
- A documentation-only follow-up branch `docs/dq03-dq04-dq06-evidence-contract-2026-12-09` defines explicit evidence requirements for DQ-03 (broker/symbol/timeframe coverage, sessions, holidays and maintenance), DQ-04 (publisher snapshot/version/revision/completeness envelope), and DQ-06 (versioned currency/instrument registry and exact broker aliases).
- This contract does not claim implementation or closure. DQ-03, DQ-04 and DQ-06 remain OPEN until validators/tests and the required operator/publisher/broker evidence are present.
- DQ-03: the existing IANA session evaluator is deterministic but is not an authoritative broker-hours or holiday feed. Unknown holiday/maintenance coverage must remain UNKNOWN.
- DQ-04: existing CSV row validation, raw hash and exact-host allowlist do not prove publisher authenticity or calendar completeness. Snapshot hashes prove byte identity only.
- DQ-06: current syntax checks do not prove ISO currency validity or broker-symbol identity. Unknown/ambiguous mappings must be quarantined; suffixes/prefixes must not be stripped or guessed.
- Execution remains disabled: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`; outputs remain `NO_TRADE` / `execution_allowed=false`.
- Demo gate ledger remains G0 PASS; G1 PASS for the stated CI checkpoints; G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%. No documentation or CI credit changes this score.


## Repository checkpoint — 2026-12-09 (post PR #196)

- Mainline includes PR #190, #192, #193, #194, #195 and #196. Latest known merge commit: `836aad292048b7c7707fa9e8876604f6ae70feec`.
- PR #196 adds offline DQ-03 coverage-manifest validation, DQ-04 calendar snapshot envelope validation, and an explicit versioned currency/instrument identity registry. Its GitHub checks passed before merge.
- Follow-up PR #197 (branch `fix/dq-evidence-runtime-integration-2026-12-09`) hardens actual evaluation boundaries: coverage is evaluated against effective dates, IANA-local holidays, declared sessions and maintenance windows; unknown maintenance returns uncovered. Calendar snapshot source URL, event-period bounds and publisher publication-vs-capture chronology are checked. DQ-06 resolution is bridged to the repository's existing canonical `InstrumentRegistry` and requires an exact venue/market/symbol match, ACTIVE contract and reviewed FX currencies.
- PR #197 is not merged until all required checks pass. These code contracts do not establish that any broker schedule, publisher snapshot, holiday set, ISO subset or broker symbol mapping has actually been supplied or independently verified.
- Demo gate score remains **2.5/7 = 35.7%**. G2 MetaEditor, G3 Strategy Tester, G4 supervised demo, G5 acceptance and G6 independent audit still require external evidence. CI is not a substitute.
- Execution remains disabled: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. No feed, credentials, hosting, paid service or broker order was used.


## DQ-to-MIEDS decision gate follow-up — PR #198

- PR #197 merged as `0e414420d0e13b3644faa32893d0eba66b21c24e`; its Python, broker-intelligence, registry and source-validation checks passed.
- PR #198 adds `mgx/dq_decision_gate.py`, which requires DQ-03 coverage, DQ-04 manually reviewed calendar completeness, and DQ-06 exact reviewed canonical instrument mapping before delegating to the existing MIEDS final review function.
- Fail-closed outcomes: uncovered session/holiday/maintenance/effective interval => `NO_TRADE`; unknown or unreviewed calendar/instrument evidence => `INSUFFICIENT_DATA`. A successful DQ gate still delegates to MIEDS, whose disposition remains `WAIT` or another review state; it does not produce an order instruction.
- PR #198 is pending CI and is not merged at this checkpoint.
- Demo gate score remains **2.5/7 = 35.7%**. No external Windows/MT5 or broker evidence has been added.

## G3 pass criteria and KEEP / PRUNE feature rule — added 2026-12-13

Status: **G3 — Strategy Tester: NOT RUN.** Demo readiness remains **2.5/7 = 35.7%**. This section defines criteria only; it adds no evidence and no score.

G3 may be marked PASS only when all of the following are produced by the owner from a MetaTrader 5 Strategy Tester run of the exact reviewed commit, with reports archived and hashed:

1. Same EX5 hash as the G2-compiled artefact, same inputs file, and the three execution locks unchanged in source (any tester-only build difference must be documented and reviewed separately).
2. Walk-forward: at least ValidationPolicy.minimum_folds folds with strictly chronological training / validation / out-of-sample windows, plus a frozen holdout not used for any tuning (mgx.strategy_validation.validate_strategy disposition PASS_FOR_HUMAN_REVIEW).
3. Realistic costs: real-tick or every-tick modelling with spread, commission, swap and slippage applied; costs deducted before metrics.
4. Out-of-sample max drawdown within ValidationPolicy.maximum_drawdown_pct, profit factor and expectancy at or above policy minimums, and trials_tested disclosed.
5. Independent reviewer sign-off. A G3 pass never authorizes live trading.

KEEP / PRUNE rule for every new feature (regime gate, news gate, dynamic throttle, smart exit, and any later feature):

- Run validation twice on the same dataset ids, folds and ValidationPolicy: baseline (feature off) and feature-on.
- mgx.strategy_validation.evaluate_feature_ablation returns **KEEP** only when both reports pass integrity checks, are comparable (same instrument, dataset ids, fold count and policy), the feature-on report is PASS_FOR_HUMAN_REVIEW, and worst out-of-sample drawdown and trade-weighted out-of-sample expectancy are not worse than baseline beyond the stated tolerances (default 0).
- Anything else is **PRUNE**: the feature is removed or stays disabled. The verdict is research-only (execution_allowed=false, human approval required).

## G3 load / execution-lock smoke run (MT5 Strategy Tester, XAUUSD primary) — 2026-12-13

Status: **G3 — Strategy Tester remains NOT RUN** for scoring. Demo readiness remains **3.5/7 = 50.0%**. This is a terminal-side load and fail-closed smoke check only; it is not a G3 pass and does not satisfy G3 criteria 2–5 above (no walk-forward folds, no frozen holdout, no cost-applied metrics, no trades, no reviewer sign-off).

Environment (owner's Windows PC DESKTOP-FUITTE9):

- MetaTrader 5 terminal / MetaTester agent build 6410; account 67322490 on RoboForex-ECN, demo, hedging mode (terminal journal: "trading has been enabled, demo account - hedging mode", "0 positions, 0 orders").
- Installed EX5 artefacts byte-identical to G2 release v1.0.0-demo.2 (Get-FileHash SHA-256 on the PC):
  - MQL5\Experts\MGX\MGX_Risk_Manager.ex5 — ae1f7f8f857092cd2642b9a43d2e3bf1fb01bb49e0e287805b6a25e49d7060d8
  - MQL5\Experts\MGX\MGX_TITAN_FX_Collector.ex5 — d9edb1f60f7624933f6f36ff1c9b457f2c99576b6978fd41da32e45402718551
  - MQL5\Scripts\MGX\MGX_Initialize_Risk_State.ex5 — 1f6edd426ceaf1ff03a24e33092e5723254f6d64afca055f3d84791a5eb08f6b
  - MQL5\Scripts\MGX\MGX_Reset_Drawdown_Lock.ex5 — f17c25ab2b87a6264afd06582533f60c07f61ab555f452b1df1f6e9fbfa63f9e
- Source execution lock unchanged: MGX_EXECUTION_BUILD_ENABLED false (compiled in). Tester inputs (g3_locks_off.set, echoed by the agent and in the report): InpAccountProfile=0 (DEMO), InpStartEnabled=false, InpAllowNewEntries=false, InpEnableAuditLog=true; all other inputs at compiled defaults.

Primary run — XAUUSD (benchmark symbol chosen by the owner):

- Expert MGX\MGX_Risk_Manager.ex5, XAUUSD M15, 2025.10.06 – 2025.10.11, Model=1 (1-minute OHLC), deposit 10000 USD, leverage 1:100, Visual=0, ShutdownTerminal=1.
- Result: "last test passed with result 'successfully finished' in 0:05:11.893"; 27,496 ticks, 460 bars, history quality 100%; final balance 10000.00 USD; total trades 0; net profit 0.00; drawdown 0.00. Terminal exited with code 0.
- EA journal: "MGX: DEMO profile and MT5 demo trade mode detected; validation-only. Execution remains locked." and "MGX EA initialized. New entries default to disabled unless explicitly enabled." Agent log contains 0 lines matching error/critical/crash/exception.
- EA audit CSV (fail-closed behaviour): 1 × DURABLE_RISK_STATE_UNAVAILABLE, 1 × MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED, 27,496 × DURABLE_RISK_STATE_RELOAD_FAILED ("new entries remain disabled"). Order-lifecycle CSV is empty (0 bytes): no order was originated.

Secondary run — EURUSD M15, 2024.01.01 – 2024.02.01, Model=0 (every tick): EA loaded and initialized with the same lock messages, but the run was stopped manually after about 8.5 minutes having simulated only up to 2024.01.02 18:15 (per-tick durable-state reload plus audit logging makes every-tick runs very slow). It produced no report and is recorded as incomplete.

Artefact SHA-256 (archived outside the repo with the owner's evidence):

- g3_xauusd_mgx_risk_manager_report.htm — e5b40b70c4a46998248c097988dd137a03ae0c9aaf363cf464d19612de755dfa
- g3_xauusd_agent.log (MetaTester agent log) — 50dbce3129312e6b148a6711ffbb407b81b1a4e319f7299d05502cbac7d90c65
- g3_xauusd_audit.csv — 8e0975d6d9f01b7c3d473e9733dc86d802073d76d13c076b4c34d3d7a0af4ab3
- g3_xauusd_strategy_tester.ini — cf768b1428b9c049a7fd4f0c6b10e4b9439c43dc4f8d1c3208ba043e6d6c55b3
- g3_locks_off.set — af9af4664885bc141870206bd245c7e3b5ba4797b72d1e535bb88d88deb8a2a0

Findings for follow-up (not fixed here): (1) in the tester the EA has no durable risk snapshot, so it fails closed on every tick; a real G3 needs a reviewed tester-only state setup. (2) DURABLE_RISK_STATE_RELOAD_FAILED is written to the audit CSV on every tick (about 3.6 MB per tester week on XAUUSD), which makes every-tick or real-tick G3 runs impractically slow and should be rate-limited.

## G3 post-fix XAUUSD benchmark (PR #256) and tester-only durable risk state initialization — 2026-12-13

Status: **G3 — Strategy Tester remains NOT RUN.** Demo readiness remains **3.5/7 = 50.0%**. Nothing in this section is a G3 pass: there is still no walk-forward, no frozen holdout, no cost-applied metrics, no trades and no reviewer sign-off.

### Verified PR #256 post-fix benchmark (rate-limited `DURABLE_RISK_STATE_RELOAD_FAILED` audit writes)

- Build under test: `MGX_Risk_Manager.ex5` compiled from `main` `92c9b6a8867d724ccb52bee428955f3767df7a25` (PR #256 merge) by GitHub Actions run `49140629763` (`MGX G2 Windows MetaEditor Compile`, `workflow_dispatch`, conclusion `success`; build ID `20261213T172944646Z`, `error_count=0`, `warning_count=0`, EX5 177,054 bytes, EX5 SHA-256 `DFA1375679FAEF1792720997DED8C164CE8924B249F06E582454219B43846381`). Run `49140629763` is the compile that produced the tested EX5; it is not itself a Strategy Tester run.
- Tester run on the owner's Windows PC DESKTOP-FUITTE9, same inputs as the pre-fix smoke run: XAUUSD M15, 2025.10.06 – 2025.10.11, Model=1, deposit 10000 USD, `InpStartEnabled=false`, `InpAllowNewEntries=false`.

| Metric | Before (smoke run above) | After PR #256 |
|---|---|---|
| Test time (MetaTester log) | `0:05:11.893` | `0:01:53.061` |
| Audit CSV size | 3,657,340 bytes | 1,065,820 bytes |
| `DURABLE_RISK_STATE_RELOAD_FAILED` rows | 27,496 | 6,874 (6,873 carry `suppressed_repeats=`) |
| Ticks / bars / history quality | 27,496 / 460 / 100% | 27,496 / 460 / 100% |
| Errors / trades / order-lifecycle CSV | 0 / 0 / 0 bytes | 0 / 0 / 0 bytes |

- Final balance 10000.00 USD. The EA still fails closed on every tick (the rate limit only throttles the audit write). Evidence SHA-256: audit CSV `1d4d9b7df903cfba9c0dfb902a7da562a1c8d2c687542bec75e627bda1e6c321`, report HTML `0cf4e6954412550226394786f1e1bdeedaa33fccacc1413d6b401dd9beaeec4c`, tester ini `cf768b1428b9c049a7fd4f0c6b10e4b9439c43dc4f8d1c3208ba043e6d6c55b3`.

### Tester-only durable risk state initialization (opt-in, default off)

- New input `InpTesterAutoInitRiskState=false` (group "08 - Strategy Tester only"). Default behaviour is unchanged: no snapshot is created and the EA fails closed.
- When `true` **and** `MQLInfoInteger(MQL_TESTER)!=0` **and** not an optimization, `OnInit` seeds a fresh V3 snapshot (same writer, schema and SHA-256 checksum as `MGX_Initialize_Risk_State.mq5`) from the tester deposit with the daily and drawdown latches cleared, audited as `TESTER_RISK_STATE_AUTOINIT`. The ordinary `LoadRiskState` / `LoadOrMigrateRiskSnapshot` reload and all checksum/scope/merge checks still run afterwards.
- Outside a single tester run the option is refused: `TESTER_RISK_STATE_AUTOINIT_REJECTED` is audited, nothing is written and the EA stays fail-closed. Failures are audited as `TESTER_RISK_STATE_AUTOINIT_FAILED`.
- Tester runs use their own file namespace `MGX_TesterRiskState_<login>_<magic>_<scope>.csv/.lock`; real/demo charts keep `MGX_RiskState_*` byte-for-byte. A tester run (whose account login can equal the connected demo account) can therefore no longer read, overwrite or create the snapshot a real/demo chart loads.
- `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false` and the `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` `INIT_FAILED` check are untouched. Reviewed tester preset: `mt5/presets/MGX_G3_tester_riskstate_autoinit.set`.
- Source-contract tests only (`mt5/tests/test_tester_risk_state_autoinit.py`); MQL5 behaviour is not proven until G2 compiles this source and a tester run shows `TESTER_RISK_STATE_AUTOINIT`. Because this adds an input, the EX5 hash will differ from the `DFA13756…6381` build; G3 criterion 1 requires the tester-only difference to be reviewed and the same EX5 hash used for the real run.

### What still blocks real G3 trades after durable state is initialized (code findings)

1. `OnTick` ends with an unconditional `return;` (comment "no EA-local signal generation, entry, break-even, trailing-stop or discretionary position-management path is invoked"). `GetSignal`, `IsNewBar`, `PlaceEntry` and `ManagePositions` have no callers anywhere in the EA.
2. `MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED` is audited once from `OnTick`; `MGX_ProcessCommandShadow` only audits `WOULD_ACCEPT` / `WOULD_VETO` (`execution=LOCKED`) and never sends orders. The command file is read without `FILE_COMMON`, i.e. from the tester agent sandbox.
3. `MGX_EXECUTION_BUILD_ENABLED` is a compile-time `false`: `runtimeEnabled` is always `false`, `PlaceEntryUnderLock` returns `EXECUTION_BUILD_LOCKED` and `ManagePositions` returns immediately.
4. The shared pause flag (`..._PAUSED`) is created as `1.0` and the EA never sets it to `0`; `OnChartEvent` re-sets it to `1.0`.
5. The G3 acceptance path (walk-forward, frozen holdout, real costs, independent review) is still entirely to be run and produced by the owner.

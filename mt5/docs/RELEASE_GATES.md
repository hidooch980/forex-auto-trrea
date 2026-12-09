# MGX MT5 EA — Release Gates and Verification Matrix

## Durable risk-state persistence — source implementation, runtime verification pending

- Account/Magic/broker-scoped snapshot: `MGX_RiskState_<login>_<magic>_<broker-scope-hash>.csv` in the MT5 common Files folder. Terminal Global Variable names use the same broker-scoped identity.
- Snapshot schema contains account login, Magic Number, broker-scope hash, broker-day key, day-start equity, historical peak equity and daily lock, with version and rolling checksum.
- Update path writes a temporary record, flushes it, then moves it into place with replacement; an exclusive lock file serializes chart instances.
- On startup the EA restores terminal Global Variables from the snapshot. Unscoped legacy Global Variables are never imported automatically because they do not prove broker identity. Missing, corrupt, malformed, incomplete or account/Magic/broker-mismatched state fails closed.
- A one-time initializer script is included for a genuinely new installation or reviewed migration. It requires a default-off confirmation toggle, an exact account/Magic/broker-specific phrase and a manually supplied historical peak; its initial daily-loss latch defaults ON; it refuses to overwrite an existing snapshot.
- This is local durability, not an external backup or anti-rollback anchor. File system semantics, MQL5 compilation, terminal restart, long-shutdown, concurrent-chart and crash-recovery behavior still require MetaEditor/MT5 runtime tests. Do not mark the gate operationally verified from source CI alone.

## Release classification

Current target: GitHub-only source package + local MetaTrader 5 terminal.

PR77 final source/test head `88b0bea4ed6a2ef65f8db74e26d7d2fd11a2c7f4` was squash-merged to main as `93f7075d392a2f9d5cbda4613a5ac074a885376d`.
Exact-head checks passed:
- Python project checks — final PR head passed; exact merge-commit main push #47784441613 passed (50/50 steps).
- MT5 source validation — exact merge-commit main push #47784441315 passed (9/9 steps).
- MGX Registry tests — final PR head passed.
- MGX Broker Intelligence tests — final PR head passed.
- Source artifact `MGX-MT5-EA-Source`: SHA-256 `dd2de151901bc2f1dbd76bfc93fd788822fdc32551ddcdc9e144ca244b159a28`. The artifact is a source ZIP, not an EX5.

No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 merged to main; exact merge-commit Python and MT5 source workflows passed |
| G1 Source and integration contracts | Local-only collector, privacy-minimized CSV, timestamp contract, risk and order-state guards | Source-level checks passed on merge commit; MetaEditor compile and terminal runtime remain unverified |
| G2 MQL5 compilation | MetaEditor build log, zero exit code, exact zero-error summary, warnings reviewed, EX5 output | Not run; requires Windows desktop MetaEditor |
| G3 Strategy Tester | Reproducible report, spread/commission/swap/slippage assumptions and holdout | Not run |
| G4 Demo forward test | Broker demo evidence, restart, disconnect, partial-fill and emergency-pause tests | Not run |
| G5 Independent risk/security review | Independent review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source verification ZIP only; not a compiled EX5 |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Architecture boundaries

- GitHub is source control and CI artifact storage only.
- EAs run locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required for the offline-core target.
- TITAN collector is local CSV only and read-only; it does not collect account identity, server name or financial fields and does not use network egress.
- Collector receive timestamps are emitted as ISO-8601 UTC strings accepted by the Python importer.
- Existing CSV header is checked before appending. An incompatible legacy header is rejected rather than silently mixing rows with different column order.
- CSV write failures pause collection and trigger a local file-handle reopen attempt before resuming.
- The importer accepts the privacy-minimized schema and remains backward-compatible with older CSV rows containing `broker_server`.
- Chart-symbol tick events are not overwritten by timer samples; other Market Watch symbols remain timer-sampled and may miss intermediate ticks. `POLL_LATEST` is not a complete tick tape.
- Risk-percent lot sizing uses `OrderCalcProfit` from entry to stop in account currency. A failed calculation blocks the order.
- Volume normalization follows broker volume min/max/step.
- Quotes and spread are revalidated immediately before order submission.
- Entry-lock release is owner-checked compare-and-swap.
- Initial R baseline is associated with the exact deal's position identifier. Missing baseline is represented by a sentinel and never reconstructed from a tightened current stop; exit/partial-close deals cannot overwrite it.
- Daily-loss lock is persisted as a one-way latch and synchronized across charts sharing account and Magic Number; the entry mutex re-reads this shared latch immediately before order send, and the Control Panel reports SAFE / PAUSED when either risk-state subsystem is unhealthy; rollover is serialized with a commit marker written last; shared equity peak uses compare-and-swap maximum. The all-time peak is initialized only during first-ever bootstrap and preserved across day rollover; if historical peak state is missing, new entries remain blocked rather than resetting drawdown. Transient rollover contention blocks new entries but can recover on a later refresh; persistent state errors remain fail-closed.
- Trade modification/close audit events distinguish accepted retcodes from unconfirmed/rejected operations.
- New entries remain disabled by default.
- These source checks do not prove MQL5 compiler correctness, Strategy Tester behavior or broker execution.

## Two-stage completion policy

### Stage A — offline core completion target

Complete and audit the source-level system without requiring paid or external infrastructure:
- all committed MGX modules have explicit status, contracts, ownership and integration paths;
- no advertised engine or role blueprint is misrepresented as a running autonomous agent;
- data, strategy, risk, account and EA boundaries are typed, fail-closed and auditable;
- deterministic source, unit, integration, regression and safety tests pass on the exact final revision;
- offline EA package, local importer, documentation and reproducible build helper are complete;
- all known source defects are fixed or explicitly recorded as external blockers;
- live order execution remains disabled until separate operational acceptance.

The EA is not yet a full runtime adapter for every MGX research engine. Its embedded strategy is a baseline EMA/RSI/ATR implementation; research engines remain separately governed until their typed data, evidence and human-review gates are integrated and tested.

### Stage B — infrastructure and operational enablement (deferred)

Add incrementally, only when approved and available:
1. MetaEditor compile, EX5 artifact and checksum.
2. Local Strategy Tester with realistic trading costs and frozen holdout/out-of-sample review.
3. Broker demo forward test, including restart, disconnect, partial fills, rejection and emergency pause.
4. Approved live market-data provider and persistent scheduler.
5. Authenticated broker account snapshots, MFA and account isolation.
6. External backup plus independently anchored anti-rollback evidence.
7. Operational Control Center, monitoring, incident response and restore drill.
8. Independent risk/security review and explicit owner acceptance.

Stage A reaching 100% must never be reported as Stage B completion, production readiness or authorization to trade.

## Acceptance criteria

- All source-contract and integration tests pass on the final PR head.
- MetaEditor compile succeeds with zero exit code, exact zero-error summary and reviewed warnings before claiming an EX5 build.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation before claiming strategy validation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.

## Mainline merge status — 2026-12-07

PR77 is merged to `main` as `93f7075d392a2f9d5cbda4613a5ac074a885376d`. Main push Python checks #47784441613 and MT5 EA Source Validation #47784441315 passed. Artifact `MGX-MT5-EA-Source` is source ZIP only (SHA-256 `dd2de151901bc2f1dbd76bfc93fd788822fdc32551ddcdc9e144ca244b159a28`), not compiled EX5. MetaEditor compilation, runtime file-lock/restart/long-shutdown/multi-chart tests, Strategy Tester and broker demo remain mandatory external gates. Live trading remains disabled.


## Risk-state regression follow-up — 2026-12-07

- The EA now validates broker-day values as real calendar dates and rejects future-day state, malformed lock values and partial state rather than rebuilding from current equity.
- Snapshot V2 persists a separate lifetime equity-drawdown lock alongside the daily-loss latch. Daily rollover may clear only the daily latch; the lifetime lock remains latched.
- V1 migration maps an active legacy combined lock to the lifetime lock conservatively. This can require operator review before new entries are permitted.
- Exact-head CI is required for every follow-up PR. MetaEditor compilation, EX5 generation, terminal restart, multi-chart contention, Strategy Tester and broker demo remain unverified external gates.
- `Scripts/MGX_Reset_Drawdown_Lock.mq5` provides an approval-gated reset that requires all MGX EAs detached and a flat account with no positions or pending orders; it preserves peak equity plus the daily-loss latch. It still requires MetaEditor compilation and terminal testing; do not clear the lock by deleting or editing files manually.


## Mainline reconciliation — 2026-12-08

The subsequent MGX audit and geometry/news hardening PRs (#150–#153) are merged. Mainline revision checked immediately before this documentation refresh: `5f56521daf8e80d42b1c769e1563fcfad8843234`. Mainline Python CI run `47946623326` completed successfully. PR #151 added geometry input validation; PR #152 made news identity-conflict quarantine independent of input order; PR #153 recorded the audit trail.

This newer Python CI result does not supersede any external acceptance gate in the matrix above. MetaEditor compile, EX5 generation, MT5 Strategy Tester, demo forward, terminal restart/recovery and independent risk/security review remain **NOT RUN / NOT VERIFIED** until actual local evidence is recorded. Live trading remains disabled. The historical PR77 artifact and its hash above are retained as historical evidence only, not as the current mainline artifact.


## Demo-first completion freeze — 2026-12-09

The current repository baseline is `a9a3b4efc8dd10f1a1f8f80b28dae2b9699261db`. Work is frozen to MT5 EA source correctness, order/risk safety, local compile/test evidence and demo readiness. New research capabilities are out of scope until the MT5 gates pass.

The canonical operator procedure, scenario matrix and evidence ledger are maintained in [DEMO_FIRST_COMPLETION_TRACKER.md](DEMO_FIRST_COMPLETION_TRACKER.md).

Current verified status:
- G2 MetaEditor/EX5: **NOT RUN**.
- G3 Strategy Tester: **NOT RUN**.
- G4 broker demo forward: **NOT RUN**.
- G5 order lifecycle/account-wide risk: **NOT ACCEPTED**.
- G6 independent audit/release linkage: **NOT RUN**.
- G7 live enablement: **DISABLED / NOT AUTHORIZED**.

No GitHub source workflow or Python test can substitute for these terminal-side gates. Preserve the compile-time execution lock and both default-off entry switches. Any future order-path commissioning must use a separately reviewed DEMO-ONLY build; no live build or live-account test is authorized by this tracker.


## Account-wide open stop-risk correction — 2026-12-09

- The EA aggregate open-risk gate evaluates every open account position, including manual trades and positions from other Magic Numbers; it no longer silently excludes non-MGX positions.
- Any position that cannot be selected, has a missing/invalid stop, or cannot be valued with `OrderCalcProfit` blocks all new entries and emits a specific audit event.
- This is a conservative stop-distance risk estimate in account currency. It does not yet include commissions, swap, slippage, gaps, correlated portfolio stress or guaranteed stop execution; those remain separate risk-model limitations.
- The change does not authorize or unlock broker order execution. Compile-time and default-off entry locks remain unchanged.
- Python source-contract tests cover the account-wide inclusion and fail-closed cases. MetaEditor, Strategy Tester and broker demo verification remain mandatory and are not implied by CI.

## Ambiguous broker order outcomes — source implementation, runtime reconciliation pending

- Before sending, the EA persists its per-bar request intent. The new account/Magic-scoped ORDER_OUTCOME_UNKNOWN terminal Global Variable is a fail-closed latch.
- Explicit broker rejection codes are classified as rejected. Unrecognized/ambiguous results are not treated as rejection and are never automatically retried.
- DONE_PARTIAL and PLACED are treated as accepted-but-unresolved because residual exposure or a live pending order may remain; they latch the same block.
- The latch is checked at startup and immediately before later order attempts. It survives EA/chart restarts through terminal Global Variables when the terminal retains its global-variable store.
- Startup now performs evidence-assisted matching of the persisted correlation token against active orders, positions and deal/order history. This does not authorize automatic latch clearing; the operator must inspect broker-terminal evidence and reconcile the outcome before any manual recovery. Never clear it merely to resume trading.
- This is source-level defensive handling only. MetaEditor compile, Strategy Tester and broker demo fault-injection remain outstanding. Execution compile-time lock and default-off switches remain unchanged.


## Restart evidence reconciliation — conservative, source-level implementation

- New requests use a compact correlation token derived from the signal bar timestamp in the broker order comment; the existing per-bar request-intent key remains persisted before send.
- When an unresolved outcome latch is found at startup, the EA searches current active orders, current positions, broker order history and deal history for an exact match on token, symbol and Magic Number.
- Positive matches are audit evidence only. A missing match is explicitly inconclusive because broker comments may be rewritten and history may be delayed or incomplete.
- The EA never automatically clears the unresolved-outcome latch or resubmits the request. The account remains blocked for operator reconciliation.
- This is not a full broker-independent reconciliation guarantee. Validate comment preservation and history availability with the target broker in Strategy Tester and demo; MetaEditor compilation remains mandatory.


## Risk-state SHA-256 integrity format — source-level implementation

- New risk snapshots are written as MGX_RISK_STATE_V3 and use the platform SHA-256 hash primitive over the canonical delimited payload.
- Existing V1 and V2 snapshots remain readable using their legacy checksum so installations can migrate forward on the next successful snapshot write.
- Hash generation failure, malformed digest, or digest mismatch rejects the snapshot and leaves risk state unhealthy/fail-closed.
- SHA-256 here is an unkeyed integrity checksum: it detects accidental corruption and unsophisticated edits, but it is NOT an authenticity/MAC signature. A person able to edit the file can recompute the hash.
- This change does NOT solve rollback/replay of an older valid snapshot, nor protect against an administrator who can alter both terminal Global Variables and common files. A trusted external monotonic anchor would be required for that threat model; no remote service is introduced.
- MetaEditor compilation and runtime corruption/migration scenarios remain mandatory. Compile-time execution lock and default-off switches remain unchanged.

## Pre-trade cost-adjusted risk — source-level implementation

- Position sizing and aggregate account-risk admission now use broker-calculated account-currency loss at adverse entry and adverse stop prices.
- The model adds explicitly configured round-turn commission plus broker fees per lot and a conservative per-lot swap reserve.
- Cost assumptions are **unverified by default**. The EA blocks new entries until the operator verifies and sets assumptions for the exact broker account and symbol. A verified zero is allowed only when it is genuinely applicable.
- Slippage is modeled as adverse points on both entry and stop exit. Commission/fees and swap reserve are configured in account currency per 1.0 lot; they are not automatically discovered from broker schedules.
- This is a conservative configured estimate, not a guarantee of realized costs. Gaps, variable commissions, financing changes and execution slippage can exceed assumptions.
- MetaEditor compile, Strategy Tester cost scenarios and broker-demo reconciliation remain mandatory. Compile-time execution lock and default-off switches remain unchanged.


## Four account profiles — source-only implementation

- One EA core, no per-account EA forks. `InpAccountProfile` defaults to DEMO.
- The EA reads `ACCOUNT_TRADE_MODE`, rejects unreadable/unknown values, blocks a DEMO profile on non-DEMO accounts, and blocks all three non-DEMO profiles in this stage.
- Existing `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING` requirement is unchanged.
- The Python offline model adds DEMO and phase-specific PROP_CHALLENGE / PROP_FUNDED metadata while preserving legacy REAL/PROP records without new profile IDs. PERSONAL_REAL remains REAL and requires its account-pinned owner `AccountLimitPolicy`.
- Challenge and funded prop rules are distinct by explicit phase. FTMO example constants are not promoted to generic firm rules.
- No risk input, signal logic, sizing calculation or order adapter was changed. The compile-time lock and both entry switches remain false.
- See [MGX_ONE_EA_FOUR_ACCOUNT_PROFILES.md](../../docs/MGX_ONE_EA_FOUR_ACCOUNT_PROFILES.md).
- Python/source-contract tests are not MetaEditor compilation, Strategy Tester or supervised broker-demo evidence.

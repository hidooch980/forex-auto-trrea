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

Latest source/test head: `b4ff0a569482f867888f63fdbd318def6324df15`. The immediately preceding head `1b017d16beedb1d895f30e3f0854a4c2855d9f34` passed all five listed workflows; exact-head CI for the latest revision is pending.
Pull-request checks on preceding exact head `1b017d16beedb1d895f30e3f0854a4c2855d9f34`:
- Python project checks #47777302721: passed.
- MT5 source validation #47777302771: passed.
- MGX Registry tests #47777302709: passed.
- MGX Broker Intelligence tests #47777302725: passed.
- The full Python push workflow #47777295918 also passed.
- Source artifact from the identical EA source revision (code commit `3691c4bc99b9115be1416f34d94aae44f143b794`): `MGX-MT5-EA-Source`, SHA-256 `384fc4a895fb040be23e1d8b05c3bd2573aa4252bbb57a731dcb18ce83e0c658`. The artifact is a source ZIP, not an EX5.
- The latest PR-head change after that source artifact updated tests only; EA source is identical.

No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 remains Draft and unmerged; owner review and merge authorization pending |
| G1 Source and integration contracts | Local-only collector, privacy-minimized CSV, timestamp contract, risk and order-state guards | Passed on preceding exact PR head `1b017d16beedb1d895f30e3f0854a4c2855d9f34`; latest source/test head awaits exact-head CI |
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

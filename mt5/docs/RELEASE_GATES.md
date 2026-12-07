# MGX MT5 EA — Release Gates and Verification Matrix

## Release classification

Current target: GitHub-only source package + local MetaTrader 5 terminal.

Latest audited PR head: `fc1f47db485ff9638300236e178082462732b1e3`.
- MT5 source validation run `47766877265`: passed.
- Full Python project checks run `47766877278` and `47766871249`: passed.
- MGX Registry tests run `47766877215`: passed.
- MGX Broker Intelligence tests run `47766877218`: passed.
- Source artifact: `MGX-MT5-EA-Source`, SHA-256 `879d86aa35ace2926e33b1546636472a15b5483e18e5f8af11e93687f3ba5900`; artifact is a source ZIP, not an EX5.
- The importer accepts both `ON_TICK` and `POLL_LATEST`; regression coverage verifies timer-sampled rows are normalized and journaled.
- Risk Manager hardening uses broker-calculated account-currency loss for risk-percent sizing, broker-step-derived volume precision, owner-checked compare-and-swap for entry-lock release, and fail-closed behavior when the original position-risk baseline is missing.
- Position modification and close operations require acceptable broker result retcodes before being recorded as confirmed.
- Entry filters reject missing, invalid and crossed quotes.
- Collector hardening separates chart-symbol OnTick capture from timer polling, validates the CSV header write and pauses/reopens after write failure.
- No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 remains Draft and unmerged; final review and owner approval pending |
| G1 Source and integration contracts | Local-only collector, no account identity/financial fields, write recovery, CSV ingestion, order-state and risk-safety contracts | Passed on exact PR head `fc1f47db485ff9638300236e178082462732b1e3`; source, Python, registry and broker-intelligence workflows all passed |
| G2 MQL5 compilation | MetaEditor build log, zero exit code, exact zero-error summary, warnings reviewed, EX5 output | Not run; requires Windows desktop MetaEditor |
| G3 Strategy Tester | Reproducible report, spread/commission/swap assumptions | Not run |
| G4 Demo forward test | Broker demo evidence, restart and disconnect tests | Not run |
| G5 Independent risk/security review | Review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source verification ZIP only; not a compiled EX5 |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Architecture boundaries

- GitHub is source control and CI artifact storage only.
- EAs run locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required for the offline-core completion target.
- The TITAN collector is local CSV only and read-only; it does not collect account identity, server name or financial fields and does not use network egress.
- CSV write failures pause collection and trigger a local file-handle reopen attempt before resuming.
- Failure to write the initial CSV header aborts collector startup rather than producing an importer-incompatible file.
- The local MGX importer accepts the privacy-minimized schema and remains backward-compatible with older CSV rows containing `broker_server`.
- Chart-symbol tick events are not overwritten by timer samples; other Market Watch symbols remain timer-sampled and may miss intermediate ticks. `POLL_LATEST` is not a complete tick tape.
- Risk-percent lot sizing uses `OrderCalcProfit` from entry to stop in account currency. A failed calculation blocks the order.
- Volume normalization follows the broker's actual volume step rather than a fixed decimal count.
- Missing original position-risk history is not reconstructed from a possibly tightened current stop; R-based management is skipped until a valid baseline exists.
- Trade modification/close audit events distinguish accepted retcodes from unconfirmed/rejected operations.
- Entry filters reject crossed quotes.
- New entries remain disabled by default in the Risk Manager EA.
- CI source-contract checks are not a MetaEditor compile, Strategy Tester run or broker execution test.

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

### Stage B — infrastructure and operational enablement (deferred)

Add incrementally, only when approved and available:
1. MetaEditor compilation and EX5 checksum.
2. Local Strategy Tester with realistic trading costs and frozen out-of-sample data.
3. Broker demo forward test, including restart, disconnect, partial fills, rejection and emergency pause.
4. Live market-data provider and persistent scheduler.
5. Broker account snapshot, identity/MFA and account-isolation controls.
6. External backup and independently anchored audit hash.
7. Operational Control Center, monitoring and incident procedures.
8. Independent risk/security review and explicit owner approval.

Stage A completion must never be reported as Stage B or live-production readiness.

## Acceptance criteria

- All source-contract and integration tests pass on the final PR head.
- MetaEditor compile succeeds with zero exit code, an exact zero-error summary and reviewed warnings before claiming an EX5 build.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation before claiming strategy validation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.

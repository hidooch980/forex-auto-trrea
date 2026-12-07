# MGX MT5 EA — Release Gates and Verification Matrix

## Release classification

Current target: GitHub-only source package + local MetaTrader 5 terminal.

Latest source revision under verification: `559cee091637cf90697a7af54591f496a6cf6770`.
- Earlier exact source-validation revision `213d10409b0dc2c2f20804e98d2f80f075775321`: MT5 source validation passed (run `47766481040`); registry and broker-intelligence workflows also passed on that revision.
- Full project CI on revision `d740ac79cd5587b5b51be223cda9c5143f431a54`: passed (run `47766415538`); this was before the later collector chart-symbol and CSV-header hardening.
- Latest collector header-write and matching regression-test changes are on `559cee091637cf90697a7af54591f496a6cf6770`; exact-head CI is pending and must pass before this revision is marked verified.
- The importer accepts both `ON_TICK` and `POLL_LATEST`; regression coverage verifies timer-sampled rows are normalized and journaled.
- Risk Manager hardening now uses broker-calculated account-currency loss for risk-percent sizing, owner-checked compare-and-swap for entry-lock release, and fail-closed behavior when the original position-risk baseline is missing.
- Position modification and close operations now require acceptable broker result retcodes before being recorded as confirmed.
- Collector hardening separates chart-symbol OnTick capture from timer polling and fails startup if the CSV header cannot be written.
- No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 remains Draft and unmerged; final review and owner approval pending |
| G1 Source and integration contracts | Local-only collector, no account identity/financial fields, write recovery, CSV ingestion, order-state and risk-safety contracts | Earlier revisions passed; latest exact-head CI pending |
| G2 MQL5 compilation | MetaEditor build log, zero exit code, exact zero-error summary, warnings reviewed, EX5 output | Not run; requires Windows desktop MetaEditor |
| G3 Strategy Tester | Reproducible report, spread/commission/swap assumptions | Not run |
| G4 Demo forward test | Broker demo evidence, restart and disconnect tests | Not run |
| G5 Independent risk/security review | Review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source verification ZIP only; not a compiled EX5 |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Architecture boundaries

- GitHub is source control and CI artifact storage only.
- EAs run locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required.
- The TITAN collector is local CSV only and read-only; it does not collect account identity, server name or financial fields and does not use network egress.
- CSV write failures pause collection and trigger a local file-handle reopen attempt before resuming.
- Failure to write the initial CSV header aborts collector startup rather than producing an importer-incompatible file.
- The local MGX importer accepts the privacy-minimized schema and remains backward-compatible with older CSV rows containing `broker_server`.
- Chart-symbol tick events are not overwritten by timer samples; other Market Watch symbols remain timer-sampled and may miss intermediate ticks. `POLL_LATEST` is not a complete tick tape.
- Risk-percent lot sizing uses `OrderCalcProfit` from entry to stop in account currency. A failed calculation blocks the order.
- Missing original position-risk history is not reconstructed from a possibly tightened current stop; R-based management is skipped until a valid baseline exists.
- Trade modification/close audit events distinguish accepted retcodes from unconfirmed/rejected operations.
- New entries remain disabled by default in the Risk Manager EA.
- CI source-contract checks are not a MetaEditor compile, Strategy Tester run or broker execution test.

## Acceptance criteria

- All source-contract and integration tests pass on the final PR head.
- MetaEditor compile succeeds with zero exit code, an exact zero-error summary and reviewed warnings.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.

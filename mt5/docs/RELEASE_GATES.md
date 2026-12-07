# MGX MT5 EA — Release Gates and Verification Matrix

## Release classification
Current target: GitHub-only source package + local MetaTrader 5 terminal.

Latest source and integration revision verified: `4f50d1c0ffcc03b35e66597509fa864a01b5b437`.
- MT5 source validation run `47764357715`: passed.
- Full project Python CI run `47764357660`: passed.
- Broker Intelligence workflow run `47764357686`: passed.
- Latest full project CI run `47765403157` on `4f50d1c0ffcc03b35e66597509fa864a01b5b437`: passed (50/50 steps), including MT5 source safety contracts and all project test groups.
- The latest run uploaded `MGX-MT5-Source-Verification`, SHA-256 `08cc23b0c5a1e1d7f7163cf645d91f282ec748b48aca434cde602e0bcdaf57d5`.
- The importer now accepts both `ON_TICK` and `POLL_LATEST`; a regression test verifies timer-sampled rows are normalized and journaled.
- The source verification artifact was uploaded successfully as `MGX-MT5-EA-Source`, SHA-256 `eefd6751d7b0de8616b0264254bf19152154292320aa9a13242a76637cbc9682`.
- No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 is Draft; final human review and merge approval pending |
| G1 Source and integration contracts | Local-only collector, no account identity/financial fields, write recovery, backward-compatible CSV ingestion, compile-helper contract | Passed on `4f50d1c0ffcc03b35e66597509fa864a01b5b437`; source safety and full project CI passed, including timer-sampled CSV ingestion regression |
| G2 MQL5 compilation | MetaEditor build log, zero exit code, exact zero-error summary, warnings reviewed, EX5 output | Not run; requires Windows desktop MetaEditor |
| G3 Strategy Tester | Reproducible report, spread/commission/swap assumptions | Not run |
| G4 Demo forward test | Broker demo evidence, restart and disconnect tests | Not run |
| G5 Independent risk/security review | Review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source verification ZIP uploaded; not a compiled EX5 |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Architecture boundaries
- GitHub is source control and CI artifact storage only.
- EAs run locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required.
- The TITAN collector is local CSV only and read-only; it does not collect account identity, server name or financial fields and does not use network egress.
- CSV write failures pause collection and trigger a local file-handle reopen attempt before resuming.
- The local MGX importer accepts the privacy-minimized schema and remains backward-compatible with older CSV rows containing broker_server.
- Timer sampling of other symbols can miss intermediate ticks; POLL_LATEST is not a complete tick tape.
- New entries remain disabled by default in the Risk Manager EA.
- CI source-contract checks are not a MetaEditor compile, Strategy Tester run or broker execution test.

## Acceptance criteria
- All source-contract and integration tests pass on the final PR head.
- MetaEditor compile succeeds with zero exit code, an exact zero-error summary and reviewed warnings.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.

# MGX MT5 EA — Release Gates and Verification Matrix

## Release classification
Current target: GitHub-only source package + local MetaTrader 5 terminal.
Latest PR-head source validation and project-wide Python CI passed on commit 78233ea1e018bb4a46764dd9ebd32a3fac5647aa. The source verification artifact was uploaded successfully. No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR #77 is Draft; final human review and merge approval pending |
| G1 Source contracts | Python tests for defaults, scope, risk gates, local-only collector and compile helper | Passed on PR head 78233ea1e018bb4a46764dd9ebd32a3fac5647aa |
| G2 MQL5 compilation | MetaEditor build log, zero exit code, zero errors, warnings reviewed | Not run; requires Windows desktop MetaEditor |
| G3 Strategy Tester | Reproducible report, spread/commission/swap assumptions | Not run |
| G4 Demo forward test | Broker demo evidence, restart and disconnect tests | Not run |
| G5 Independent risk/security review | Review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source verification ZIP uploaded; not a compiled EX5 |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Architecture boundaries
- GitHub is source control and CI artifact storage only.
- EAs run locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required.
- The TITAN collector is local CSV only and read-only; it does not collect account financial or identity fields and does not use network egress.
- Timer sampling of other symbols can miss intermediate ticks; POLL_LATEST is not a complete tick tape.
- New entries remain disabled by default in the Risk Manager EA.
- CI source-contract checks are not a MetaEditor compile, Strategy Tester run or broker execution test.

## Acceptance criteria
- All source-contract tests pass on the final PR head.
- MetaEditor compile succeeds with zero exit code, zero errors and reviewed warnings.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.
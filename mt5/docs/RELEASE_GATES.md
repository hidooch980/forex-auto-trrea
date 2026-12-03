# MGX MT5 EA — Release Gates and Verification Matrix

## Release classification
Current target: GitHub-only source package + local MetaTrader 5 Expert Advisor.
Current evidence level: source implemented; latest EA source and Strategy Arena tests are committed. The MGX MT5 EA Source Validation workflow passed on commit `a91ae2235727aaf3a057e6e2a83d59740db383e7`; project-wide Python checks passed on current branch head 5e552ab5398c6f170b39244855c48c4077b019ef. No MetaEditor compile, EX5 artifact, Strategy Tester report, broker demo report or production verification is asserted here.

## Gate matrix

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Repository integrity | Branch, reviewed diff, no secrets | PR remains draft; final human review pending |
| G1 Source contracts | Python tests for defaults, scope, risk gates, no remote runtime | Passed on `a91ae2235727aaf3a057e6e2a83d59740db383e7` for the EA-specific workflow |
| G2 MQL5 compilation | MetaEditor build log, zero errors, warnings reviewed | Not run: requires MetaEditor on a Windows desktop; local helper added but not executed |
| G3 Strategy Tester | Reproducible report, spread/commission/swap assumptions | Not run |
| G4 Demo forward test | Broker demo evidence, restart and disconnect tests | Not run |
| G5 Independent risk/security review | Review of sizing, account-wide caps, order states and recovery | Not run |
| G6 Release packaging | Exact source revision, checksum, release notes; EX5 only if compiler evidence exists | Source ZIP only |
| G7 Live enablement | Explicit owner approval after G0-G6 and broker-specific checks | Disabled |

## Broker Intelligence module
- Provider-neutral due-diligence engine and synthetic unit tests added in mgx/brokers.py.
- Current scope: supplied evidence validation, criterion-specific source types, weighted score + coverage, stale-evidence handling, hard-stop states and a disabled MT5 handoff contract.
- No live broker dossiers, account connections, real broker ranking or EA integration are claimed.

## Additional research module
- Offline Strategy Arena accepts normalized closed-trade CSV, calculates net expectancy/R, profit factor, realized drawdown and tail R, and always remains research-only. Synthetic unit tests are included. It does not execute trades or auto-promote a strategy.

## Architecture boundaries
- GitHub is source control and CI artifact storage only.
- The EA runs locally inside the user's MT5 terminal.
- No VPS, domain, web host, remote DB, external API or cloud execution loop is required.
- The baseline signal is EMA crossover + RSI confirmation on completed candles.
- ATR is used for initial SL distance; RR multiplier determines TP.
- Shared daily risk state, aggregate open SL risk (including projected new order risk), cross-chart entry mutex, processed-bar intent and initial-risk keys are local to one MT5 terminal and keyed by account login + Magic Number.
- It is not globally shared between devices, separate MT5 installations, accounts or different Magic Numbers.
- Existing positions are not force-liquidated when a daily/drawdown lock is reached; new entries are blocked.
- Break-even/trailing requires a running terminal.
- The chart close button only closes eligible positions for the current chart symbol.

## Known limitations and risk review items
- A local MetaEditor PowerShell helper is provided to compile, validate the log, copy EX5 to `dist/` and write a SHA-256 manifest. It has not been executed in this environment.
1. This is a baseline rules strategy, not an empirically validated trading edge.
2. MQL5 source static tests cannot detect all compiler errors or broker-specific runtime defects.
3. Tick value and contract sizing can vary by symbol and account currency; confirm risk in Strategy Tester and demo.
4. A terminal-local Global Variable is not a broker-side circuit breaker and can be removed or differ across terminals.
5. Account-wide counts and aggregate open-risk are scoped to this EA Magic Number in one terminal; other EAs/manual trades and other MT5 installations are not included.
6. Per-bar intent + mutex reduce duplicates but do not replace broker-side reconciliation after ambiguous responses. A position can lose more than planned due to gaps, slippage, rejected stop modifications or broker outages.
7. News filters, external AI, social sentiment, order-flow feeds and broker auto-discovery are not connected.
8. No strategy optimizer should write live parameters automatically. Candidate settings require frozen out-of-sample and walk-forward validation.

## Acceptance criteria
- All source-contract tests pass on the final PR head.
- MetaEditor compile succeeds with zero errors and reviewed warnings.
- Strategy Tester runs on multiple symbols/timeframes with costs and out-of-sample separation.
- Demo tests cover netting/hedging, partial fills, rejection, restart, connection loss, stop-level restrictions and emergency pause.
- Risk sizing is independently checked against broker contract specifications.
- PR review is complete; no merge or live enablement is automatic.

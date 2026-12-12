# MGX ASI V4.0 — Offline crisis cost replay

V4.0 establishes a reproducible baseline for evaluating when the system has
insufficient evidence to trade. This tool adds an incremental execution-cost
scenario to already-closed trades and compares each candidate with a zero-trade
baseline. It does not reconstruct market paths, fills or open-position equity,
and does not run orders or promote strategies.

## Run the synthetic fixture

    python mt5/crisis_replay.py --manifest mt5/fixtures/v4-crisis-demo/manifest.json --trades mt5/fixtures/v4-crisis-demo/trades.csv --costs mt5/fixtures/v4-crisis-demo/costs.csv

The fixture is handcrafted to exercise the all-negative branch. No PnL here is
a real V3 outcome, historical result, or proof of trading edge. The report
contains SHA-256 digests of the exact inputs, sample sizes, before/after PnL,
expectancy, realized drawdown, an explicit NO_TRADE baseline and limitations.
Positive stressed PnL flags a candidate for research review only. Incomplete
samples never produce an all-negative conclusion for the full set.

## Intake for V3 evidence

1. Save the original MT5 Strategy Tester report or separated broker demo export
   offline. Record the EA/strategy commit, symbol(s), timeframes, period,
   account currency, presets, provenance, and applied costs. Preserve the
   original outputs so an independent reviewer can reconcile normalization.
2. Normalize only closed trades into the Strategy Arena columns. Use net PnL
   after baseline execution costs. Each strategy run needs the same declared
   frozen UTC window, currency and comparable starting capital.
3. Document the reason, source and calculation of **incremental** scenario
   costs. Include exactly one row per trade ID/strategy ID, even when the
   additional cost is zero. Do not subtract costs already included in net PnL.
4. Save the manifest and replay report privately. An operator-declared export
   is not verified by the application. Do not send account numbers, credentials
   or broker identifiers to GitHub Actions.

For full V3 reproduction, the independent reviewer still needs the original
market/quote source, exact Strategy Tester settings, cost assumptions, and
run IDs. This V4.0 replay is a narrower cost check. Chronological out-of-sample
tests, clustered Monte Carlo, drift detection and independent approval are
later gates, not achievements of this tool.

## V4.1 research prototype: time-block Monte Carlo

    python mt5/robustness_lab.py --manifest mt5/fixtures/v4-crisis-demo/manifest.json --trades mt5/fixtures/v4-crisis-demo/trades.csv --costs mt5/fixtures/v4-crisis-demo/costs.csv --seed 44 --simulations 500 --block-days 1 --min-active-days 2 --drawdown-limit 0.05 --max-loss-probability 0.45 --max-breach-probability 0.1

The example policy values are **only fixture settings**, not proposed account
limits. The runner aggregates stressed close PnL by UTC day and applies common
sampled adjacent calendar-day blocks across all strategies. It reports p95
daily realized drawdown, downside net-PnL quantiles and the fraction of sample
paths that breach supplied thresholds. It abstains for insufficient samples or
when no candidate meets the research limits. Results are not prospective
probabilities. The five-figure sample count is not a substitute for more observed
days; choose and document block length and thresholds before seeing results.

## Modules and acceptance order

| Stage | Module | Evidence gate |
| --- | --- | --- |
| V4.0 | Cost replay and explicit abstention | Match original V3 data/run IDs; reproduce net PnL and reasons; independent reconciliation |
| V4.1 | Real Cost and Monte Carlo | Observer-supplied costs and measured evidence separated; frozen policy and clustered bootstrap reviewed |
| V4.2 | Strategy Evolution, AI Tournament, Drift, Failure Prediction, Confidence Calibration | Immutable versions, preregistered out-of-sample splits, calibrated forecasts and NO_TRADE competitor; no automatic promotion |
| V4.3 | Market DNA, Liquidity, News, Sessions, Correlation, Digital Twin | Point-in-time inputs, source coverage and freshness evidence, offline shadow results; labels distinguish missing data |
| V4.4 | Execution Guardian, Smart Exit simulation, Incident Intelligence, Immune System, Experience Memory | Advisory/shadow only; independent veto, replayable incidents, human-approved policy changes; no order endpoint |
| V4.5 | Persian Copilot and dashboard | Cite recorded evidence, show confidence limits, label synthetic/live, no claims without data |
| V5 | Supervised demo | MetaEditor build, Strategy Tester, broker demo, restart/recovery and independent review before any controlled demo pilot |

Only the reproducible cost replay, block bootstrap and basic abstention on their
reported evidence are implemented here. Other capabilities remain incomplete
or on existing research foundations until their evidence gates are passed.

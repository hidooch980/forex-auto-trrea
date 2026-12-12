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

The reproducible cost replay, block bootstrap, descriptive performance drift
and offline tournament are implemented here. Other capabilities remain
incomplete or on existing research foundations until their evidence gates pass.

## V4.2 additions: performance drift and offline tournament

```bash
python mt5/model_tournament.py \
  --manifest mt5/fixtures/v4-tournament-demo/manifest.json \
  --trades mt5/fixtures/v4-tournament-demo/trades.csv \
  --costs mt5/fixtures/v4-tournament-demo/costs.csv \
  --policy mt5/fixtures/v4-tournament-demo/policy.json
```

The example is intentionally synthetic. It has three candidates: one is
flagged during selection, one is a viable runner-up in selection, and the
highest eligible selection score is vetoed in the final window. The runner-up
is never evaluated in the final window or substituted for the vetoed
candidate. The run emits `NO_TRADE`. Example dates, digests and limits are
fixture settings, not recommended policies or results for V3.

### Protocol

- Each candidate has a declared version SHA-256. Freeze candidate versions and
  policy, deduct only explicitly incremental costs, and define UTC cutoffs
  before reading evaluation outcomes. Record original settings and costs
  out-of-band. The app records hashes of the complete manifest, CSVs and policy,
  but does not attest that any declaration is truthful or preregistered.
- Partition by close time: reference `[start, reference_end)`, selection
  `[reference_end, selection_end)`, and evaluation
  `[selection_end, evaluation_end)`. This follows the chronological principle
  in [Hyndman and Athanasopoulos, time series cross-validation](https://otexts.com/fpp3/tscv.html)
  while using a fixed split, **not** rolling validation. Do not treat this as
  a sealed out-of-sample experiment: an auditor needs entry/feature/label
  timing, different frozen runs and evidence the holdout was not inspected.
- Report mean stressed net PnL divided by declared initial risk, the fraction
  of nonpositive trades, and the maximum realized drawdown at close timestamps.
  Require both count and active UTC day minimum per applicable window.
  Drift flags are deterministic limit breaches, not statistical significance.
  Positions closed simultaneously are aggregated before measuring drawdown.
- Rank only selection results that beat `NO_TRADE` after costs and pass drift
  gates. An unresolved top tie or missing selection evidence for any candidate
  abstains. The final window can veto only the one selected candidate; no reranking.
  Passing means `RESEARCH_REVIEW_REQUIRED`, never authorization or promotion.

This implements a descriptive drift gate and a tournament prototype only.
It does not generate strategies, calibrate model confidence, estimate failure
probabilities, implement independent governance, run MetaTrader, or merge
risk gates into execution. Compare the separate block-bootstrap result and
request an independent audit before relying on any research result.

## V4.2 additions: offline confidence calibration

```bash
f=mt5/fixtures/v4-confidence-demo
python mt5/confidence_lab.py --manifest "$f/manifest.json" --trades "$f/trades.csv" \
  --costs "$f/costs.csv" --forecasts "$f/forecasts.csv" --policy "$f/policy.json"
```

This input selects one declared immutable model version. Every closed trade
in that strategy needs a single forecast, timestamped strictly before the
declared entry. The binary outcome is **positive closed net PnL after supplied
incremental stress cost**; exact zero is nonpositive. Labels from fit must
resolve before the cutoff. Evaluation forecasts must originate in the later
window; crossing the split or embargo causes rejection, not reassignment.

Fixed probability bins are smoothed toward the fit-period base rate with two
prior observations. Evaluation does not learn or change any bin. Lack of
coverage, all-one-class windows, or a sparse fit bin used in evaluation
causes abstention. Compare mean Brier loss against both the raw predictions
and the frozen constant prior; report binned calibration error diagnostically.
See [Murphy and Winkler, diagnostic verification of probability forecasts](https://doi.org/10.1016/0169-2070(92)90028-8).

The sample is deliberately constructed to gain on both baselines. This is a
reproducible descriptive check, not evidence of a good trading model,
prospective gains, or a validated probability of failure. It does not evaluate
skipped signals, verify the timing of feature production, or attest that the
operator froze the proposed policy. Independent timing and run provenance
review remains necessary. The calibration module does not feed execution,
orders, the tournament ranking, or strategy promotion.

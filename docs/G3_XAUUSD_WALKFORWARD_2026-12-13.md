# G3 offline walk-forward + frozen holdout — XAUUSD, consensus engine v1 (2026-12-13)

**Result: FAIL (not a G3 pass).** G3 stays **NOT PASSED**; demo readiness stays **3.5/7 = 50.0%**. Nothing here enables trading: MGX_EXECUTION_BUILD_ENABLED false, InpStartEnabled=false, InpAllowNewEntries=false, DEMO only. No MQL5 file changed. This PR is based on the unmerged PR #261 branch (feat/mgx-consensus-voting-engine) because the harness imports mgx/consensus.

## Data (real broker bars, exported read-only)

Exported 2026-12-13 19:49–19:50 UTC from the running MT5 terminal (build 6410) on the owner's PC with the MetaTrader5 Python package (copy_rates_range / copy_rates_from_pos). Account 67322490, RoboForex-ECN, demo, hedging. No orders, no input changes, MT5 not restarted. Raw CSVs are not committed (no repo convention for broker data); they are archived on the PC (C:\Users\MOLLAZEHI\mgx_g3_data) and on the box (/workspace/g3-data).

| File | Rows | First bar (server time) | Last bar (server time) | SHA-256 |
|---|---|---|---|---|
| XAUUSD_M15.csv | 99,999 | 2022-09-13 13:00 | 2026-12-11 23:45 | c33b9e1a97867d89d4b2055e63ee64d2fd65a5942094fdc41961f0a4758bd69e |
| XAUUSD_H1.csv | 93,358 | 2000-06-20 00:00 | 2026-12-11 23:00 | 84bcb778ab1f3cf745d786584d5c3ac9f701464ef84c7537172b3720e5b5e643 |
| XAUUSD_H4.csv | 18,296 | 2015-01-02 08:00 | 2026-12-11 20:00 | 907a25e40c9d03d51c29c51f49bcfd4a72ca2ebe28fd821832243cca9536ed12 |

M15 is capped by the terminal's 100,000 max-bars setting (about 4.2 years). Server time is converted to UTC as New York time + 7 h (the last Friday bar closes at 22:00 UTC, consistent with that). Symbol info: digits 2, point 0.01, contract 100 oz, floating spread, swap long −60 / short +19 points, triple swap Wednesday. Commission 20 USD per million per side (RoboForex ECN XAUUSD spec page).

## Method (pre-registered in commit fa6bf544 before the first run)

- Signal: mgx/consensus defaults (8 voters, quorum 6/8, ≥3/4 directional, mean confidence ≥0.55, opposite vote or context BLOCK vetoes), ReferenceRiskGate DEMO profile. Decisions on every closed M15 bar from bar 400 (99,600 decisions).
- No tuning: trials_tested = 1. The 12-trial PARAMETER_GRID was not used, because validate_strategy turns any trials_tested > 1 into INSUFFICIENT_DATA (multiple-testing correction is not implemented).
- Fills (offline, pessimistic): entry at the decision bar close; stop 1.5 ATR, target 2R, break-even at 1R, ATR trail from 1.5R, 24-bar time stop; stop checked before target inside a bar; gap fills at the open. One position at a time. Risk 0.25% of fixed 10,000 USD. DEMO daily loss lock 1% applied.
- Costs deducted before metrics: per-bar real spread from the export, commission 20/mio per side, slippage 5 points per side (assumption), long swap per night (short credit ignored). Stress rerun: 2× spread and 10 points slippage per side.
- Segments: last 20% of time = frozen holdout (2026-02-06 02:00 → 2026-12-11 22:15 UTC, run once). The rest is cut into 6 equal blocks S1–S6; fold k = train S_k, validation S_k+1, out-of-sample S_k+2 (4 folds, OOS S3–S6).
- ValidationPolicy: 4 folds; ≥30 training, ≥15 validation, ≥15 OOS per fold, ≥20 holdout trades; max drawdown 5.0% (DEMO total limit); PF ≥ 1.2; expectancy ≥ 0.
- Baseline for KEEP/PRUNE: the EA's own GetSignal (EMA 20/50 cross on M15 + RSI 52–70 / 30–48), with the same exits, costs and folds.

## Results (base costs)

Consensus v1. Disposition from validate_strategy: INSUFFICIENT_DATA (fold 1 training block S1 has 15 trades, below 30; that reason stops the validator from also checking metrics). On the metrics every OOS fold and the holdout fail.

| Segment | Trades | Win % | PF | Net USD | Expectancy | Max DD % |
|---|---|---|---|---|---|---|
| In-sample S1+S2 | 97 | 31.96 | 0.58 | −613.34 | −6.32 | 8.41 |
| OOS fold 1 (S3) | 53 | 33.96 | 0.91 | −64.91 | −1.22 | 2.81 |
| OOS fold 2 (S4) | 105 | 32.38 | 0.76 | −301.33 | −2.87 | 3.20 |
| OOS fold 3 (S5) | 208 | 33.17 | 0.81 | −454.93 | −2.19 | 6.77 |
| OOS fold 4 (S6) | 198 | 34.34 | 0.92 | −169.33 | −0.86 | 3.00 |
| Frozen holdout | 384 | 33.85 | 0.85 | −551.27 | −1.44 | 6.28 |
| All trades | 1,045 | 33.49 | 0.82 | −2,155.12 | −2.06 | 22.75 |

Baseline (EA EMA/RSI): REJECT. OOS PF 0.98 / 0.68 / 0.87 / 0.85, holdout PF 0.80, net −359.15, DD 5.82%.

KEEP/PRUNE (evaluate_feature_ablation): **PRUNE** (feature_on_not_passing:INSUFFICIENT_DATA, oos_drawdown_worsened: worst OOS DD 6.77% vs baseline 6.18%). Consensus expectancy (−1.63/trade) was less bad than baseline (−1.86) but both lose money.

Stress (2× spread, 10 pt slippage): consensus holdout PF 0.83, net −630.95; all folds worse. Same PRUNE.

## G3 criteria check (mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md)

| # | Criterion | Measured | Status |
|---|---|---|---|
| 1 | MT5 Strategy Tester run of the G2 EX5 hash, same inputs | Offline Python replay; the EX5 has no signal path | NOT MET |
| 2 | ≥ minimum_folds walk-forward + frozen holdout, PASS_FOR_HUMAN_REVIEW | 4 folds + holdout run; disposition INSUFFICIENT_DATA | FAIL |
| 3 | Real/every-tick modelling, spread, commission, swap, slippage before metrics | Costs applied before metrics; M15 OHLC bars, not ticks | PARTIAL |
| 4 | OOS DD ≤ 5%, PF ≥ 1.2, expectancy ≥ 0, trials disclosed | PF 0.76–0.92, expectancy < 0 in all OOS folds and holdout; DD 6.77% fold 3, 6.28% holdout; trials 1 | FAIL |
| 5 | Independent reviewer sign-off | none | NOT MET |

## Limitations

- Bar-level simulation, not tick-level; intrabar order is assumed pessimistic.
- No historical news calendar: the news voter got an empty calendar (neutral). With real news blocking, trade count would fall; it would not turn negative expectancy positive on its own.
- No DXY series on this broker: DXY voter always abstains (as designed).
- Short swap credit ignored; slippage is an assumption; server-time offset is inferred.
- One frozen default parameter set; no tuning. The holdout is now used and must not be reused for any tuned variant.

## Reproduce

    python -m mgx.g3_walkforward --data-dir /workspace/g3-data --out-dir /workspace/g3-evidence/2026-12-13

Evidence (box): /workspace/g3-evidence/2026-12-13/ — g3_results.json (9c3f25da…a192619), decisions.jsonl, trades_*.csv.

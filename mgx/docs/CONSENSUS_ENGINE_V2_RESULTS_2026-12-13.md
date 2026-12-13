# Consensus engine v2 — development walk-forward + new holdout, XAUUSD (2026-12-13)

**Result: all three v2 variants FAIL.** G3 stays **NOT PASSED**; demo readiness stays **3.5/7 = 50.0%**.
Research only: shadow signals, no orders, no MQL5 change, hard invariants untouched
(MGX_EXECUTION_BUILD_ENABLED false, InpStartEnabled=false, InpAllowNewEntries=false, DEMO only).

Pre-registration: commit 07594789 (mgx/docs/CONSENSUS_ENGINE_V2_PREREG.md), pushed before any v2 run.
No rule, variant or threshold was changed after it. Variants tried: **3** (plus v1 as reference).

## Run facts

- Data: same RoboForex-ECN export as G3 v1 (dataset hash `b4334cdf04e9d0bf78f51ea4fc36a1430f08a437aebc62beb80d1bfb181e3317`). M15 2022-09-13 → 2026-12-11 (server time, converted to UTC as New York + 7 h).
- Fills: M15 bars, stop-before-target inside a bar, gap fills at open (no tick data available). No XAUUSD tick or M5 export was present in /workspace/g3-data when the run started or finished, so no tick fills were used.
- Costs: real per-bar spread, commission 20 USD/million/side, slippage 5 points/side, long swap −60 points/night (triple Wednesday), short swap credit ignored.
- Development bounds (UTC): 2022-09-19T18:00:00Z, 2023-03-02T23:00:00Z, 2023-08-14T04:00:00Z, 2024-01-25T09:00:00Z, 2024-07-07T14:00:00Z, 2024-12-18T19:00:00Z, 2025-06-01T00:00:00Z. S1 has almost no trades: the voters need H1/H4 warm-up and the first v1 trade is in January 2023.
- New holdout: 2025-06-01T00:00:00Z → 2026-02-06T00:00:00Z (run once, all variants together). Consumed v1 holdout: 2026-02-06T00:00:00Z → 2026-12-11T22:15:00Z — reference only.
- Strategy version hash: `816e979111c79e3f3c50388b2b3169115ce3607e59ea42a5de908570dd7aec2d`.
- Harness check: the v1 reference reproduces the original G3 holdout exactly (384 trades, net −551.27 USD, PF 0.853).

## Diagnosis (v1, development period only, 404 trades)

- Gross edge ≈ 0: mean gross −0.02 R/trade; costs 0.107 R/trade; net −0.127 R, PF 0.78.
- 70% of exits are stops (incl. break-even/trail), 16% targets; 164 trades lost a full −1 R.
- MFE: 45% reach +1 R, 17% +2 R, only 4% +3 R. Stopped losers that had reached +1 R first: 2%.
- H4: 328 trades with the H4 trend, 76 with H4 flat, 0 against (the trend voter already forbids counter-trend entries).
- No session/hour bucket is reliably profitable (Asia PF 0.81, London 0.70, overlap 0.65, NY late 0.60; 21–01 UTC PF 1.54 on only 38 trades).

## Variant rules

Shared: v1 voters, quorum, Risk Gate, 0.25% risk, stop 1.5×ATR(14). Break-even at +1R, 1.0×ATR trail from +1R, 48-bar time stop.
Filters (veto only): H4 EMA20/50 + close must agree with the side; no entries 21:00–00:59 UTC; 01:00–06:59 UTC only on a break of the prior 16-bar high/low.

- **v2a_rr3_trail_h4_liq**: target 3R.
- **v2b_rr3_trail_h4_liq_agree7**: target 3R, agree count ≥ 7.
- **v2c_rr2_trail_h4_liq**: target 2R.

Development entries removed by each filter (v1 entries before 2025-06-01): v2a_rr3_trail_h4_liq: {"V2_LOW_LIQUIDITY_HOUR":85,"ENTER":398,"V2_ASIA_NO_BREAKOUT":216,"V2_AGAINST_OR_FLAT_H4_TREND":111}; v2b_rr3_trail_h4_liq_agree7: {"V2_AGREE_BELOW_THRESHOLD":396,"ENTER":316,"V2_AGAINST_OR_FLAT_H4_TREND":91,"V2_LOW_LIQUIDITY_HOUR":7}; v2c_rr2_trail_h4_liq: {"V2_LOW_LIQUIDITY_HOUR":85,"ENTER":398,"V2_ASIA_NO_BREAKOUT":216,"V2_AGAINST_OR_FLAT_H4_TREND":111}.
(Counts are per v1 bar signal, before the one-position-at-a-time rule.)

## Per-window results

### consensus_v1_reference (base costs)

| Window | Trades | Win % | PF | Net USD | Exp. USD | Max DD % |
|---|---|---|---|---|---|---|
| S1 (train only) | 1 | 0 | 0 | -26.23 | -26.226 | 0.26 |
| S2 (train only) | 79 | 29.11 | 0.472 | -668.49 | -8.462 | 7.56 |
| S3 (OOS) | 60 | 38.33 | 1.106 | 76.63 | 1.277 | 1.99 |
| S4 (OOS) | 35 | 31.43 | 0.72 | -129.81 | -3.709 | 2.03 |
| S5 (OOS) | 80 | 32.5 | 0.769 | -231.69 | -2.896 | 3.16 |
| S6 (OOS) | 149 | 35.57 | 0.893 | -187.19 | -1.256 | 3.29 |
| Dev OOS S3–S6 combined | 324 | 34.88 | 0.88 | -472.06 | -1.457 | 7.58 |
| **NEW holdout** 2025-06-01→2026-02-06 | 257 | 32.68 | 0.843 | -437.07 | -1.701 | 6.09 |
| Consumed holdout (reference only) | 384 | 33.85 | 0.853 | -551.27 | -1.436 | 6.28 |

### v2a_rr3_trail_h4_liq (base costs)

| Window | Trades | Win % | PF | Net USD | Exp. USD | Max DD % |
|---|---|---|---|---|---|---|
| S1 (train only) | 0 | — | — | — | — | — |
| S2 (train only) | 41 | 43.9 | 0.738 | -165.42 | -4.035 | 2.83 |
| S3 (OOS) | 31 | 48.39 | 0.849 | -64.57 | -2.083 | 1.56 |
| S4 (OOS) | 15 | 46.67 | 0.871 | -30.11 | -2.007 | 0.81 |
| S5 (OOS) | 37 | 45.95 | 0.628 | -183.55 | -4.961 | 2.34 |
| S6 (OOS) | 90 | 50 | 0.897 | -103.31 | -1.148 | 2.27 |
| Dev OOS S3–S6 combined | 173 | 48.55 | 0.823 | -381.54 | -2.205 | 5.66 |
| **NEW holdout** 2025-06-01→2026-02-06 | 159 | 49.69 | 0.945 | -91.87 | -0.578 | 3.05 |
| Consumed holdout (reference only) | 228 | 44.74 | 0.885 | -271.3 | -1.19 | 4.89 |

### v2b_rr3_trail_h4_liq_agree7 (base costs)

| Window | Trades | Win % | PF | Net USD | Exp. USD | Max DD % |
|---|---|---|---|---|---|---|
| S1 (train only) | 0 | — | — | — | — | — |
| S2 (train only) | 26 | 34.62 | 0.545 | -214.47 | -8.249 | 2.95 |
| S3 (OOS) | 20 | 40 | 0.588 | -142.35 | -7.117 | 1.72 |
| S4 (OOS) | 13 | 38.46 | 0.464 | -123.39 | -9.492 | 1.35 |
| S5 (OOS) | 33 | 48.48 | 0.778 | -92.81 | -2.813 | 1.92 |
| S6 (OOS) | 75 | 49.33 | 0.856 | -119.97 | -1.6 | 2.09 |
| Dev OOS S3–S6 combined | 141 | 46.81 | 0.738 | -478.53 | -3.394 | 5.47 |
| **NEW holdout** 2025-06-01→2026-02-06 | 125 | 50.4 | 0.944 | -71.64 | -0.573 | 3.28 |
| Consumed holdout (reference only) | 182 | 47.25 | 0.966 | -59.72 | -0.328 | 4.75 |

### v2c_rr2_trail_h4_liq (base costs)

| Window | Trades | Win % | PF | Net USD | Exp. USD | Max DD % |
|---|---|---|---|---|---|---|
| S1 (train only) | 0 | — | — | — | — | — |
| S2 (train only) | 41 | 43.9 | 0.673 | -206.21 | -5.029 | 2.79 |
| S3 (OOS) | 31 | 48.39 | 0.743 | -109.48 | -3.531 | 1.56 |
| S4 (OOS) | 16 | 50 | 0.863 | -31.85 | -1.99 | 0.93 |
| S5 (OOS) | 37 | 45.95 | 0.54 | -227.23 | -6.141 | 2.34 |
| S6 (OOS) | 91 | 49.45 | 0.863 | -139.56 | -1.534 | 2.39 |
| Dev OOS S3–S6 combined | 175 | 48.57 | 0.766 | -508.11 | -2.904 | 5.84 |
| **NEW holdout** 2025-06-01→2026-02-06 | 159 | 49.69 | 0.906 | -157.88 | -0.993 | 3.35 |
| Consumed holdout (reference only) | 229 | 45.41 | 0.842 | -371.36 | -1.622 | 4.91 |

## Stress

| Strategy | Scenario | Dev OOS PF | Dev OOS net | NEW holdout trades | PF | Net USD | Max DD % |
|---|---|---|---|---|---|---|---|
| consensus_v1_reference | base | 0.88 | -472.06 | 257 | 0.843 | -437.07 | 6.09 |
| consensus_v1_reference | stress_2x_slippage | 0.841 | -643.76 | 257 | 0.82 | -510.27 | 6.5 |
| consensus_v1_reference | stress_2x_spread_2x_slippage | 0.793 | -868.56 | 257 | 0.795 | -592.18 | 7.18 |
| v2a_rr3_trail_h4_liq | base | 0.823 | -381.54 | 159 | 0.945 | -91.87 | 3.05 |
| v2a_rr3_trail_h4_liq | stress_2x_slippage | 0.789 | -462.54 | 159 | 0.92 | -136.67 | 3.26 |
| v2a_rr3_trail_h4_liq | stress_2x_spread_2x_slippage | 0.747 | -570.44 | 159 | 0.891 | -188.42 | 3.54 |
| v2b_rr3_trail_h4_liq_agree7 | base | 0.738 | -478.53 | 125 | 0.944 | -71.64 | 3.28 |
| v2b_rr3_trail_h4_liq_agree7 | stress_2x_slippage | 0.71 | -540.83 | 125 | 0.918 | -106.14 | 3.48 |
| v2b_rr3_trail_h4_liq_agree7 | stress_2x_spread_2x_slippage | 0.671 | -628.13 | 125 | 0.889 | -145.98 | 3.77 |
| v2c_rr2_trail_h4_liq | base | 0.766 | -508.11 | 159 | 0.906 | -157.88 | 3.35 |
| v2c_rr2_trail_h4_liq | stress_2x_slippage | 0.734 | -590.01 | 159 | 0.881 | -202.68 | 3.61 |
| v2c_rr2_trail_h4_liq | stress_2x_spread_2x_slippage | 0.692 | -699.01 | 159 | 0.853 | -254.43 | 3.99 |

## Verdicts (pre-registered criteria)

| Strategy | Verdict | Failed checks | Holdout one-sided p | Significant at α=0.0167 |
|---|---|---|---|---|
| consensus_v1_reference | **FAIL** | dev_oos:S3=pf<1.2;S4=pf<1.2,expectancy<0;S5=pf<1.2,expectancy<0;S6=pf<1.2,expectancy<0; new_holdout:pf<1.2,expectancy<0,dd>5%; stress_2x_slippage_fails | 0.878 | no |
| v2a_rr3_trail_h4_liq | **FAIL** | dev_oos:S3=pf<1.2,expectancy<0;S4=trades<30,pf<1.2,expectancy<0;S5=pf<1.2,expectancy<0;S6=pf<1.2,expectancy<0; new_holdout:pf<1.2,expectancy<0; stress_2x_slippage_fails | 0.6207 | no |
| v2b_rr3_trail_h4_liq_agree7 | **FAIL** | dev_oos:S3=trades<30,pf<1.2,expectancy<0;S4=trades<30,pf<1.2,expectancy<0;S5=pf<1.2,expectancy<0;S6=pf<1.2,expectancy<0; new_holdout:pf<1.2,expectancy<0; stress_2x_slippage_fails | 0.6112 | no |
| v2c_rr2_trail_h4_liq | **FAIL** | dev_oos:S3=pf<1.2,expectancy<0;S4=trades<30,pf<1.2,expectancy<0;S5=pf<1.2,expectancy<0;S6=pf<1.2,expectancy<0; new_holdout:pf<1.2,expectancy<0; stress_2x_slippage_fails | 0.7119 | no |

Validator (mgx.strategy_validation, trials_tested=1 per run): INSUFFICIENT_DATA for every strategy (S1 has <30 training trades, and several windows have too few trades). With trials_tested=3 it would refuse by design (multiple-testing correction not implemented).

## Reading

- The v2 exits raise the win rate from ~33% to ~49% (break-even + trail turns many losers into small wins/scratches) but cut the average winner; PF stays 0.74–0.95. The 3R target is hit on only ~6% of v2a trades in development OOS (10 of 173).
- The filters remove about half of the entries without improving the remaining trades enough: the entry signal has no edge before costs, so exit and filter changes cannot make it profitable.
- v2a/v2b lose less than v1 on the new holdout (PF 0.945/0.944 vs 0.843, DD 3.1–3.3% vs 6.1%), but still lose money, are far from PF 1.2 and are not statistically different from zero (p ≈ 0.61–0.62). This is not evidence of an edge.

## Limitations

- Bar fills (M15, stop-first), not ticks; intrabar order of stop/target/trail is approximated.
- No historical news calendar (news voter neutral) and no DXY series (DXY voter always abstains), so the panel is effectively 6 voters.
- The new holdout lies inside v1's published OOS blocks S5/S6; no v1/v2 rule was chosen from it, but it is not pristine.
- One broker, one symbol, ~4.2 years of M15 (terminal max-bars cap). Fixed 10,000 USD equity, no compounding.
- Offline Python replay only; G3 criterion 1 (MT5 Strategy Tester of the G2 EX5) is still NOT MET.

## Recommendation

Do not spend more variants on exits/filters of this entry. Any next attempt needs a different entry hypothesis, registered in advance, tested with tick data and a holdout that starts after 2026-12-11 (forward/shadow data), because both historical holdouts are now used.

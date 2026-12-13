# Shadow M5 XAUUSD scalper - tick-level evaluation (2026-12-13)

Shadow-only research. No order path, no MQL5 change. EA invariants untouched (MGX_EXECUTION_BUILD_ENABLED false, InpStartEnabled=false, InpAllowNewEntries=false, DEMO only).

## Verdict

| Strategy | Verdict (base costs, all 4 WF windows + holdout) |
|---|---|
| orb | **FAIL** |
| vwap_mr | **FAIL** |

Both candidates FAIL the pre-registered rule. Parameters were committed (commit 12b38e14) before any test and were not tuned.

## Data

- M5 bars: 99999 rows, 2025-07-14T10:30:00 .. 2026-12-11T23:50:00 server time, sha256 281c60c84d80138071fc3198a1382926688928432925a2f386131037bda07cda
- Ticks: 70866698 ticks over 140 server days, 2026-06-01T01:00:01 .. 2026-12-11T23:54:59, per-day sha256 in evidence ticks_sha256.txt (manifest sha256 f23e4d21607058e5e43f79f7ea39437f2439aca20df4d2e3f28d2fcb960540f0)
- Source: RoboForex-ECN demo terminal on owner PC, read-only export while MT5 PID 20728 kept running; no orders, no input or risk-state changes

## Rules (pre-registered, see mgx/scalper_m5/preregistration.json)

- **orb**: range = first 3 M5 bars after 10:00 and 16:30 server (London / NY open). First M5 close beyond range +/- 0.1 ATR14 within the next 12 bars -> enter next bar open. Stop 1.0 ATR14, target 1.5R, time exit 60 min, one decision per session, skip if range > 2.5 ATR.
- **vwap_mr**: 10:00-19:00 server; close more than 2.0 ATR14 from intraday VWAP with RSI7 < 20 (long) / > 80 (short). Target = distance to VWAP, stop 1.0 ATR14, time exit 45 min, 6-bar cooldown.
- Filters: spread <= 40 points, ATR regime ratio (ATR14 / median of previous 1440 bars) in [0.6, 2.5], no entries after 22:00 server. News blackout NOT applied (no historical calendar).
- DEMO risk: 10,000 USD start per window, 0.25% risk per trade, 1% daily loss lock, 5% max-DD lock, one position at a time.
- Costs: real tick bid/ask spread, commission 20 USD per million per side, slippage 5 pts per side (stress 10 pts). Swap not charged (no overnight holds).

## Tick-level results

### orb - base

| Window | Days | Trades | Win % | PF | Net USD | Exp USD | Max DD % | Avg hold s | Median hold s | <30 s % | Profitable <30 s % | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WF1 2026-06-01..2026-07-08 | 28 | 48 | 50.0 | 1.299 | 162.52 | 3.39 | 1.38 | 1245.4 | 1008.1 | 0.0 | 0.0 | yes |
| WF2 2026-07-09..2026-08-17 | 28 | 43 | 32.6 | 0.674 | -215.3 | -5.01 | 3.44 | 1026.9 | 654.0 | 2.3 | 0.0 | no |
| WF3 2026-08-18..2026-09-24 | 28 | 40 | 32.5 | 0.668 | -203.5 | -5.09 | 2.19 | 1077.6 | 597.0 | 0.0 | 0.0 | no |
| WF4 2026-09-25..2026-11-03 | 28 | 44 | 45.5 | 1.03 | 17.38 | 0.4 | 1.91 | 957.3 | 605.7 | 2.3 | 0.0 | no |
| HOLDOUT 2026-11-04..2026-12-11 | 28 | 38 | 36.8 | 0.768 | -126.53 | -3.33 | 2.37 | 785.3 | 586.1 | 0.0 | 0.0 | no |

### orb - stress_2x_slippage

| Window | Days | Trades | Win % | PF | Net USD | Exp USD | Max DD % | Avg hold s | Median hold s | <30 s % | Profitable <30 s % | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WF1 2026-06-01..2026-07-08 | 28 | 48 | 45.8 | 1.107 | 64.03 | 1.33 | 2.27 | 1185.9 | 954.3 | 0.0 | 0.0 | no |
| WF2 2026-07-09..2026-08-17 | 28 | 43 | 32.6 | 0.657 | -229.57 | -5.34 | 3.57 | 1026.8 | 654.0 | 2.3 | 0.0 | no |
| WF3 2026-08-18..2026-09-24 | 28 | 40 | 30.0 | 0.578 | -271.38 | -6.78 | 2.8 | 1069.1 | 591.4 | 0.0 | 0.0 | no |
| WF4 2026-09-25..2026-11-03 | 28 | 44 | 45.5 | 1.008 | 4.71 | 0.11 | 1.96 | 957.4 | 605.7 | 2.3 | 0.0 | no |
| HOLDOUT 2026-11-04..2026-12-11 | 28 | 38 | 34.2 | 0.674 | -185.63 | -4.88 | 2.35 | 813.0 | 586.0 | 0.0 | 0.0 | no |

### vwap_mr - base

| Window | Days | Trades | Win % | PF | Net USD | Exp USD | Max DD % | Avg hold s | Median hold s | <30 s % | Profitable <30 s % | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WF1 2026-06-01..2026-07-08 | 28 | 59 | 42.4 | 1.166 | 131.93 | 2.24 | 2.05 | 1418.4 | 1123.4 | 1.7 | 0.0 | no |
| WF2 2026-07-09..2026-08-17 | 28 | 58 | 34.5 | 0.897 | -94.55 | -1.63 | 2.96 | 1302.6 | 1098.4 | 0.0 | 0.0 | no |
| WF3 2026-08-18..2026-09-24 | 28 | 62 | 40.3 | 0.905 | -82.32 | -1.33 | 2.37 | 1556.2 | 1724.3 | 0.0 | 0.0 | no |
| WF4 2026-09-25..2026-11-03 | 28 | 62 | 41.9 | 1.338 | 289.22 | 4.66 | 1.5 | 1552.9 | 1442.3 | 0.0 | 0.0 | yes |
| HOLDOUT 2026-11-04..2026-12-11 | 28 | 61 | 39.3 | 1.352 | 284.35 | 4.66 | 2.39 | 1594.5 | 1641.3 | 0.0 | 0.0 | yes |

### vwap_mr - stress_2x_slippage

| Window | Days | Trades | Win % | PF | Net USD | Exp USD | Max DD % | Avg hold s | Median hold s | <30 s % | Profitable <30 s % | Pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| WF1 2026-06-01..2026-07-08 | 28 | 59 | 42.4 | 1.15 | 119.84 | 2.03 | 2.05 | 1417.2 | 1080.7 | 1.7 | 0.0 | no |
| WF2 2026-07-09..2026-08-17 | 28 | 58 | 34.5 | 0.872 | -118.66 | -2.05 | 3.13 | 1302.5 | 1098.5 | 0.0 | 0.0 | no |
| WF3 2026-08-18..2026-09-24 | 28 | 62 | 40.3 | 0.894 | -91.9 | -1.48 | 2.41 | 1554.7 | 1724.3 | 0.0 | 0.0 | no |
| WF4 2026-09-25..2026-11-03 | 28 | 62 | 41.9 | 1.318 | 272.85 | 4.4 | 1.57 | 1548.2 | 1442.3 | 0.0 | 0.0 | yes |
| HOLDOUT 2026-11-04..2026-12-11 | 28 | 61 | 39.3 | 1.325 | 265.28 | 4.35 | 2.44 | 1594.5 | 1641.3 | 0.0 | 0.0 | yes |

## Supplementary bar-level run (does not decide PASS)

Full M5 history in 5 equal windows, base costs, conservative SL-first when SL and TP fall in one bar.

| Strategy | Window | Trades | Win % | PF | Net USD | Max DD % |
|---|---|---|---|---|---|---|
| orb | BAR1 from 2025-07-14 | 94 | 45.7 | 1.123 | 147.91 | 2.11 |
| orb | BAR2 from 2025-10-25 | 92 | 37.0 | 0.749 | -331.13 | 5.14 |
| orb | BAR3 from 2026-02-05 | 88 | 33.0 | 0.588 | -504.69 | 5.16 |
| orb | BAR4 from 2026-05-19 | 117 | 41.0 | 0.922 | -120.2 | 2.64 |
| orb | BAR5 from 2026-08-30 | 109 | 40.4 | 0.905 | -140.97 | 2.98 |
| vwap_mr | BAR1 from 2025-07-14 | 108 | 31.5 | 0.716 | -499.9 | 5.08 |
| vwap_mr | BAR2 from 2025-10-25 | 52 | 23.1 | 0.414 | -493.95 | 5.19 |
| vwap_mr | BAR3 from 2026-02-05 | 115 | 35.7 | 0.944 | -86.96 | 3.8 |
| vwap_mr | BAR4 from 2026-05-19 | 147 | 39.5 | 1.121 | 248.29 | 2.45 |
| vwap_mr | BAR5 from 2026-08-30 | 170 | 41.2 | 1.285 | 638.21 | 2.0 |

## Limitations

- Ticks cover only ~6 months (2026-06-01..2026-12-11); each window is ~5-6 weeks and 38-62 trades.
- No news blackout (no historical economic calendar).
- Session times are fixed in server time (EET/EEST); NY open drifts by 1 h during the 2-3 weeks of US/EU DST mismatch.
- Slippage is a fixed assumption, not measured; ticks are RoboForex demo-ECN quotes; no latency or requotes modelled.
- vwap_mr passed WF4 and the holdout but failed WF1-WF3 (PF 0.90-1.17); under the pre-registered rule this is FAIL, and a pass on the most recent period alone is not evidence of an edge.
- SGB forbids automated trading EAs, so even a PASS would only allow shadow signals for manual trading.

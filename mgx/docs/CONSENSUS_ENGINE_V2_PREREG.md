# Consensus engine v2 — pre-registration (XAUUSD, 2026-12-13)

Committed **before any v2 result exists**. Research only: shadow signals, no orders. No MQL5 change.
Hard invariants untouched (MGX_EXECUTION_BUILD_ENABLED false, InpStartEnabled=false,
InpAllowNewEntries=false, DEMO only, PAUSED fail-closed, hedging-only INIT_FAILED check).

## Diagnosis that motivated the variants (development period only)

Source: v1 G3 evidence (/workspace/g3-evidence/2026-12-13), trades with entry **before 2025-06-01** only
(404 trades), via mgx/g3_engine_v2_diagnosis.py. Trades on/after 2025-06-01 were not inspected.

- Gross edge is about zero: mean gross −0.02 R per trade; costs take 0.107 R per trade; net −0.127 R, PF 0.78.
- Exits: 284 stop (70%, incl. break-even/trail stops), 65 target, 36 time, 19 gap. 164 trades lost a full −1 R.
- MFE: 45% of trades reach +1 R, 31% +1.5 R, 17% +2 R, 8% +2.5 R, 4% +3 R. Of the trades stopped at a loss,
  only 2% had ever reached +1 R. **So a wider target is expected to be reached rarely.**
- H4 trend: 328 trades WITH the H4 trend, 76 with H4 FLAT, **0 against** (the trend voter already forbids it).
  PF with 0.79 vs flat 0.73. A strict H4 filter therefore only removes the FLAT trades.
- Sessions (UTC): Asia 01–07 PF 0.81 (135), London 07–12 PF 0.70 (92), overlap 12–17 PF 0.65 (49),
  NY late 17–21 PF 0.60 (90), rollover 21–01 PF 1.54 (38). No session is clearly good; the 21–01 bucket is
  small and noisy, and is skipped anyway for liquidity/spread reasons (not chosen from its result).

Expectation written down now: exit and filter changes cannot create an edge where the entry has none
before costs. The most likely outcome is FAIL.

## Variants (exactly 3; frozen in mgx/consensus/v2.py)

All keep the v1 voters, v1 quorum (6/8, ≥3 directional, mean conf ≥0.55, opposite/context veto),
Risk Gate, sizing (0.25% of 10,000 USD), and stop 1.5×ATR(14, M15). Shared exit ladder:
break-even at +1R, ATR trail (1.0×ATR) from +1R, time stop 48 M15 bars (12 h).
Shared filters (veto only): H4 EMA20/50 + close must point the trade's way (FLAT vetoes);
no entries 21:00–00:59 UTC; 01:00–06:59 UTC entries only when the decision close breaks the
high (long) / low (short) of the previous 16 closed M15 bars.

| Variant | Target | Extra |
|---|---|---|
| v2a_rr3_trail_h4_liq | 3R | — |
| v2b_rr3_trail_h4_liq_agree7 | 3R | agree count ≥ 7 (v1 needs 6) |
| v2c_rr2_trail_h4_liq | 2R | — |

## Data split

- Development: first decision (2022-09-17) → 2025-06-01 00:00 UTC, 6 equal segments S1–S6,
  4 folds (train S_k, validation S_k+1, OOS S_k+2), OOS windows S3–S6.
- **New holdout: 2025-06-01 → 2026-02-06 00:00 UTC.** Run once, after the development results are recorded,
  for all three variants together. Nothing is selected or changed after it.
  Caveat: this period was inside v1's OOS blocks S5/S6, whose aggregate v1 metrics were published in PR #264.
  No v1 or v2 rule was chosen from that period, but it is not pristine.
- Consumed holdout (v1 G3): 2026-02-06 → 2026-12-11. Reported for reference only, labelled CONSUMED;
  never used for a verdict or a choice.

## Fills and costs

M15 bars (no XAUUSD tick export exists on the box at registration time): entry at the decision bar close,
stop checked before target inside a bar, gaps fill at the open, one position at a time, DEMO daily loss
lock 1%. Costs: real per-bar spread, commission 20 USD per million per side, slippage 5 points per side,
long swap −60 points/night (triple Wednesday), short swap credit ignored (conservative).
Stress: 2× slippage (10 points/side). Also reported, not a gate: 2× spread + 2× slippage.

## Pass criteria (unchanged from G3)

A variant PASSES only if all hold:
1. Every development OOS window S3–S6: ≥30 trades, PF ≥ 1.2, expectancy ≥ 0, max DD ≤ 5%.
2. New holdout: ≥30 trades, PF ≥ 1.2, expectancy ≥ 0, max DD ≤ 5%.
3. Same two checks under the 2× slippage stress.

Multiple testing: 3 variants tried (plus v1 as reference). The one-sided p-value of mean net P&L
in the holdout is reported against a Bonferroni α = 0.05/3 ≈ 0.0167; a PASS that is not significant
there is flagged as weak evidence. A PASS would still only allow shadow observation on demo, never
execution, and G3 also needs the MT5 Strategy Tester criterion.

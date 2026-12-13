# MGX Consensus Voting Engine — design and shadow reference model

**Status: design plus a Python reference model that runs in shadow mode only.**

- Nothing in this document or in `mgx/consensus/` places, simulates or authorizes a trade. The package has no network, broker, clock or file-system access beyond what a caller hands it, and every decision it returns carries `execution_allowed = false`.
- **G3 — Strategy Tester: NOT RUN.** No walk-forward, holdout or cost-applied result exists for this engine, and the ledger in `mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md` is unchanged: demo readiness stays **3.5/7 = 50.0%**.
- Execution locks stay false: `MGX_EXECUTION_BUILD_ENABLED false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. No MQL5 file is changed by this work.
- **Nothing trades until G3 actually passes** (and G4, G5 and G6 after it). A green CI run on this model proves the code behaves as specified. It says nothing about whether the rules make money.

## خلاصه (فارسی)

ایده: چند «رأی‌دهنده» مستقل هر کدام فقط از کندل‌های **بسته‌شده** نظر می‌دهند (خرید، فروش یا ممتنع). ورود فقط وقتی پیشنهاد می‌شود که حد نصاب (پیش‌فرض ۶ از ۸) برسد، هیچ رأی مخالفی نباشد، و هیچ شرط محیطی (اخبار، اسپرد، سشن، نوسان) مسدود نکرده باشد. بعد «Risk Gate» فعلی EA حرف آخر را می‌زند و فقط می‌تواند سخت‌گیرتر کند، نه شل‌تر. همه‌چیز فعلاً فقط در حالت سایه (Shadow) است: پیشنهاد و لاگ می‌سازد، سفارش نمی‌دهد. تا G3 (والک‌فوروارد + هولداوت روی XAUUSD) واقعاً اجرا و قبول نشود، هیچ معامله‌ای باز نمی‌شود. ادعای «۱ دلار به ۴۰ هزار دلار در ۷۲ ساعت» تأییدنشده است و هدف ما نیست.

## 1. Where the idea came from, and what is not claimed

A social-media post described a crypto system in which about twelve AI bots vote, a trade opens only when roughly ten of twelve agree, and a risk gate holds a final veto. The same post claimed a roughly **$1 to $40,000 gain in 72 hours**.

- **That claim is unverified.** The post labelled itself "reportedly" and "AI content" and gave no wallet address, trade history or audit. It is not a performance target, not a benchmark and not evidence for or against this design.
- Only the *architecture* is borrowed: independent voters, a high quorum, a veto, and a final risk gate. The MGX version is for XAUUSD (forex/metals), uses closed bars only, and is judged by G3, not by anecdotes.

## 2. What exists today (inspection summary)

| Area | What the repo has | Use here |
|---|---|---|
| EA signal path | `GetSignal` (EMA 20/50 cross + RSI band + ATR), `PlaceEntry`/`PlaceEntryUnderLock`, `ManagePositions` in `MGX_Risk_Manager.mq5`. | **Dead code.** `OnTick` ends in an unconditional `return;` ("no EA-local signal generation, entry, break-even, trailing-stop … path is invoked"), `PlaceEntryUnderLock` and `ManagePositions` also return early while `MGX_EXECUTION_BUILD_ENABLED` is false. |
| EA risk vetoes | Durable daily/lifetime locks, PAUSE global, account-profile table (only `DEMO` eligible), Device ID mismatch, SGB overlay, tester-only state. | Mirrored by `ReferenceRiskGate`. |
| EA inbound command contract | `MGX_ProcessCommandShadow` and `mgx/ea_command_contract.py`: MGX Core may write one proposal; the EA only logs `WOULD_ACCEPT / WOULD_VETO` and never trades. | Natural phase-2a hand-off (section 11). |
| Python indicators and structure | `mgx/technical_indicators.py`, `mgx/market_structure.py` (simple-average ATR/RSI, `Candle`), `mgx/session_calendar.py`, `mgx/economic_event_gate.py`, `mgx/multi_timeframe.py`. | `Candle`, the ATR/RSI convention and `SessionDefinition` are reused. |
| SGB prop rules | `mgx/prop_firm_sgb_rules.py` (buffers 4 % / 10 % / 2.5 %, 1.7 % for 100k/200k, automated-trading EAs not permitted). | Imported by the reference Risk Gate. |
| Validation tooling | `mgx/strategy_validation.py` (`ValidationPolicy`, `validate_strategy`, `evaluate_feature_ablation`), `mt5/strategy_arena.py`, G3 criteria in the tracker. | The G3 plan (section 10) feeds these. |
| Data loader | `mgx/mt5_ohlc_ingest.load_closed_ohlc_csv` reads the MT5 closed-OHLC v2 export. | Used by the shadow helper. **No XAUUSD bar file is committed**, so no shadow result exists (section 9). |

## 3. Architecture

```
 closed bars M15/H1/H4 (+ DXY H1, spread quote, news calendar)  -- supplied by the caller, no fetching
                         │
              MarketView (rejects any bar not closed at decision time)
                         │
   ┌─────────── 4 directional voters ───────────┐   ┌───────── 4 context voters ─────────┐
   │ trend_mtf  momentum  market_structure  dxy  │   │ volatility  session  spread  news │
   │ LONG | SHORT | ABSTAIN                      │   │ ENDORSE | ABSTAIN | BLOCK         │
   └──────────────────────┬──────────────────────┘   └───────────────┬───────────────────┘
                          └──────────── Vote(voter, stance, confidence, reason_code) ──┘
                                                │
                              Aggregator (quorum, participation, veto)
                                                │  proposal LONG | SHORT | none
                                                ▼
                         Risk Gate  — final veto, tighten-only (locks, PAUSED, SGB, Device ID, caps)
                                                │
                              Execution planner (size from risk %, SL/TP/exit ladder)
                                                │
                       FinalDecision: NO_TRADE | RISK_VETO | SHADOW_WOULD_ENTER
                                                │
                              Audit rows (every vote + reason)
```

The panel is eight voters, not twelve. Eight independent and *defensible* opinions are what closed-bar XAUUSD data can support; more voters built from the same OHLC series would mostly repeat each other and make the quorum look stronger than the evidence is.

## 4. Voters

Every voter is a pure function `vote(MarketView) -> Vote`: no clock, no I/O, no hidden state. A `Vote` holds voter name, kind, stance, confidence in [0, 1] and an uppercase **reason code**. Defaults below are the shipped parameters; they change only through the frozen grid (section 10).

**Why four voters are conditions, not opinions.** Volatility regime, session, spread and news have no view on direction. Forcing them to say LONG or SHORT would invent a direction. Instead they `ENDORSE` (conditions are acceptable for the side being evaluated), `ABSTAIN` (conditions are marginal) or `BLOCK` (conditions are unsafe, an unconditional veto). An ENDORSE counts toward the quorum of whichever side the directional voters lean to.

| # | Voter | Kind | Rule (closed bars only) | Abstain / block reason codes |
|---|---|---|---|---|
| 1 | `trend_mtf` | directional | EMA 20/50 on M15, H1, H4. A timeframe is UP when fast > slow and close > slow (DOWN mirrored). LONG when ≥ 2 timeframes are UP and none DOWN (SHORT mirrored). Confidence mixes aligned share and EMA separation in ATRs. | `INSUFFICIENT_HISTORY`, `TREND_MIXED` |
| 2 | `momentum` | directional | M15 RSI(14) in 55–75 and 10-bar rate of change ≥ +0.3 ATR gives LONG; RSI 25–45 and ≤ −0.3 ATR gives SHORT. Exhausted RSI (above 75 or below 25) abstains instead of chasing. | `MOMENTUM_NEUTRAL`, `MOMENTUM_EXHAUSTED_UP/DOWN`, `INSUFFICIENT_HISTORY` |
| 3 | `market_structure` | directional | Confirmed fractal swings (2 bars each side, all already closed). Break of structure: close above the last swing high (LONG) or below the last swing low (SHORT). Without a break, higher-high/higher-low (or lower-low/lower-high) structure votes with lower confidence. Structure that contradicts the break lowers the vote to abstain. | `INSUFFICIENT_SWINGS`, `STRUCTURE_UNCLEAR` |
| 4 | `dxy_correlation` | directional, **optional** | H1 dollar-index bars. Only votes while the last 48 H1 returns of gold and DXY correlate ≤ −0.3. DXY uptrend (EMA 10/30) votes SHORT, downtrend votes LONG; confidence is \|correlation\|. | `DXY_NO_DATA` (**ABSTAIN if no data**), `DXY_STALE`, `DXY_INSUFFICIENT_OVERLAP`, `DXY_CORR_WEAK`, `DXY_FLAT` |
| 5 | `volatility_regime` | context | M15 ATR(14) divided by the median of the last 96 rolling ATR values. ENDORSE between 0.7 and 1.8. | ABSTAIN `VOL_COMPRESSED`, `VOL_ELEVATED`; **BLOCK** `VOL_SHOCK` (≥ 2.5) |
| 6 | `session` | context | London 08:00–16:30 and New York 08:00–17:00 local time (DST-correct through `SessionDefinition`). Overlap confidence 1.0, one session 0.7. | ABSTAIN `SESSION_OFF_HOURS`; **BLOCK** `SESSION_ROLLOVER` (NY 16:45–18:15), `SESSION_WEEKEND` (Friday from 16:30 NY to Sunday 18:00 NY) |
| 7 | `spread_liquidity` | context | Spread at the decision instant: at most 60 points, at most 10 % of M15 ATR, and at most 2.5 × the median of recent spreads. | **BLOCK** `SPREAD_UNKNOWN`, `SPREAD_INVALID`, `SPREAD_NO_ATR_REFERENCE`, `SPREAD_WIDE`, `SPREAD_VS_ATR`, `SPREAD_SPIKE` |
| 8 | `news_window` | context | **Input-driven.** The caller passes a calendar snapshot (`as_of_utc` plus events). USD HIGH-impact event: BLOCK from 60 minutes before to 30 minutes after. MEDIUM: ABSTAIN within ±15 minutes. LOW ignored. The EA never calls `WebRequest`. | **BLOCK** `NEWS_HIGH_IMPACT_WINDOW`, `NEWS_DATA_MISSING`, `NEWS_CALENDAR_STALE` (older than 72 h), `NEWS_AS_OF_IN_FUTURE`; ABSTAIN `NEWS_MEDIUM_IMPACT_WINDOW` |

Fail-closed rules: a voter that raises is replaced by `ABSTAIN VOTER_ERROR` (directional) or `BLOCK VOTER_ERROR` (context). Missing spread or news data blocks. Missing DXY data only abstains, because the voter is optional.

## 5. Threshold rule (quorum)

`ConsensusConfig` defaults, all configurable and validated:

| Field | Default | Meaning |
|---|---|---|
| `min_agree` | 6 | Voters agreeing with the side (directional votes for it plus ENDORSE). "6 of 8". |
| `min_directional_agree` | 3 | At least 3 of the 4 directional voters. Stops four condition voters carrying a trade with one directional opinion. |
| `min_participation` | 6 | Non-abstaining voters (agree plus opposite). Abstains lower participation but never count as opposition. |
| `veto_opposite_count` | 1 | One opposite directional vote vetoes, even at 7 of 8. |
| `min_mean_confidence` | 0.55 | Mean confidence of the agreeing voters. |

The side is the one with more directional votes; a tie is `DIRECTIONAL_CONFLICT`. Checks run in a fixed order and the first failure is the reason code: `BLOCKED_BY_CONTEXT`, `NO_DIRECTIONAL_VOTES`, `DIRECTIONAL_CONFLICT`, `OPPOSITE_VETO`, `INSUFFICIENT_PARTICIPATION`, `QUORUM_NOT_MET`, `DIRECTIONAL_QUORUM_NOT_MET`, `LOW_CONFIDENCE`, else `QUORUM_MET`.

Worked examples (default config):

- 8 of 8 LONG: passes.
- 6 of 8 (DXY and one context voter abstain): passes, participation 6.
- 7 agree plus 1 opposite directional vote: `OPPOSITE_VETO`.
- 7 agree plus a news BLOCK: `BLOCKED_BY_CONTEXT`.
- 5 agree, 3 abstain: `INSUFFICIENT_PARTICIPATION`.
- Without DXY data the best case is 7 of 8, and all three other directional voters must agree.

A pass only produces a *proposal*. It does not authorize anything.

## 6. Execution layer (shadow plan)

- **Sizing:** `lots = equity × risk% ÷ (stop distance × value per price unit per lot)`, rounded **down** to the volume step and capped at the broker maximum. Below the minimum lot there is no plan (`PLAN_LOT_BELOW_MIN`); it is never rounded up. XAUUSD reference: 100 USD per 1.00 price move per lot. The MQL5 port must size with `OrderCalcProfit`, as the EA already does.
- **Risk %:** default 0.25 %. The effective risk is `min(proposed, Risk Gate cap)`.
- **Entry:** reference price = last closed close, plus the quoted spread for LONG.
- **Stop:** 1.5 × ATR(14) (grid: 1.5 or 2.0); refused if inside the broker stops level.
- **Exit ladder:** take-profit at 2R; break-even trigger at 1R; ATR trail from 1.5R at 1 × ATR; time stop after 24 bars. The ladder must be strictly ordered (break-even < trail start < target).

## 7. Risk Gate — final veto, tighten-only

`RiskGate.evaluate(request) -> RiskGateVerdict` is consulted only after a consensus pass.

- The verdict has `risk_reasons`, `lock_reasons` and a `max_risk_pct` cap. Any risk reason, or a cap of 0, makes the action `RISK_VETO`, even for an 8/8 consensus.
- **It can only tighten.** The engine applies `min(proposed, cap)`, so a gate cannot raise risk. A gate that raises, returns the wrong type or returns NaN becomes `RISK_VETO RISK_GATE_ERROR`. A failed consensus never reaches the gate, and the gate cannot turn NO_TRADE into a trade.
- `ReferenceRiskGate` mirrors the EA: `PAUSED`, `STATE_UNHEALTHY`, `DEVICE_ID_MISMATCH`, `PROFILE_BLOCKED` (only DEMO eligible, same limits table as `MGX_ProfileLimits`), `SGB_AUTOMATED_ENTRIES_NOT_PERMITTED` (SGB rules forbid automated-trading EAs), daily/total/open-risk limits (SGB buffers when an SGB account size is set), `MAX_POSITIONS_REACHED`, `RISK_STATE_INVALID`.
- **Locks are reported separately.** `EXECUTION_BUILD_LOCKED`, `START_DISABLED`, `NEW_ENTRIES_DISABLED` appear as `lock_reasons`. With the shipped state they are always present, so a shadow run can still say "consensus and risk would have passed" (`SHADOW_WOULD_ENTER`) while `execution_allowed` stays false. Even with every lock input true, the model returns `execution_allowed = false`: the package has no execution path at all.

## 8. Audit events

One row per vote and per stage, schema `mgx-consensus-audit.v1`, keyed by a `decision_id` (SHA-256 over symbol, decision time, config version and every vote):

`CONSENSUS_VOTE` ×8 (voter, stance, confidence, reason code, detail) → `CONSENSUS_RESULT` (side, reason, agree / directional / opposite / participation / abstain / blocked / mean confidence) → `RISK_GATE_VERDICT` (risk reasons, lock reasons, cap) → `EXECUTION_PLAN` (entry, lots, risk %, SL, TP) → `CONSENSUS_DECISION` (final action and reason). Every row carries `shadow_only=true`, `execution_allowed=false`. Same inputs give byte-identical rows. In the EA these map onto `AuditEvent(event, details)` with the same event names and `key=value` details.

## 9. No look-ahead, and the shadow-run helper

- `ClosedBars.build` raises `LookAheadError` for any bar whose open + timeframe is after the decision time, and `MarketView` refuses bars built for a different decision time. Decision time is the instant the last M15 bar closed, so the higher-timeframe bars still forming are not visible. A decision more than one bar after the last close is `DATA_STALE`.
- Pivots are confirmed only by bars to their right that are themselves closed. The news voter blocks a calendar whose `as_of` is later than the decision.
- Tests assert that poisoning every bar after the decision changes no vote, and that truncating the data changes no earlier decision (verified by mutation: re-admitting the forming bar makes three tests fail).
- `python -m mgx.consensus.shadow --ohlc-csv bars.csv --symbol XAUUSD` replays decisions over an MT5 closed-OHLC v2 export and reports counts of actions, reason codes and voter stances. It computes **no profit or loss** and is **not a backtest**.
- **Data status: the repository contains no XAUUSD closed-bar export, so no shadow run was made and no result is reported.** The export has no spread column; without `--assumed-spread-points` the spread voter blocks every decision, and an assumed constant is recorded in the summary as an assumption, not a measurement. Without `--news-csv` the news voter blocks too. Tests use clearly synthetic bars (`mgx/consensus/synthetic.py`) and say nothing about gold.

## 10. G3 validation plan (walk-forward plus holdout, XAUUSD primary)

G3 stays **NOT RUN** until the owner produces the evidence below from the exact reviewed commit. This section extends the existing G3 pass criteria; it does not replace them.

1. **Data.** XAUUSD is the benchmark symbol. Use real-tick or every-tick modelling with spread, commission, swap and slippage applied *before* metrics. Archive and hash the data, the `.set` file, the EX5 hash (must equal the G2 artefact) and the reports.
2. **Frozen holdout first.** Before any tuning, cut the most recent contiguous block of history (suggested: the last 20 %) and seal it. It is run **once**, at the very end, with the single parameter set chosen from the folds.
3. **Walk-forward folds.** At least `ValidationPolicy.minimum_folds` strictly chronological folds of training, validation and out-of-sample windows, with no overlap and no shuffling. Parameters are chosen on training and validation only.
4. **Fixed parameter grid.** `mgx.consensus.grid.PARAMETER_GRID` (min_agree 5/6/7, trend EMA 20/50 or 34/89, stop 1.5/2.0 ATR) = **12 trials**, hash-pinned by a test. The grid is committed before the run. The number reported as `trials_tested` is at least 12; widening the grid after seeing out-of-sample data voids the run and the new total must be disclosed.
5. **No peeking.** No decision may use bars after its decision time (enforced in code and tests). Out-of-sample and holdout results never feed back into parameters, voter rules, thresholds or the choice of symbols/dates. If a rule changes after an out-of-sample look, that window is burned and a new untouched window is needed.
6. **Report out-of-sample only.** Headline numbers are out-of-sample and holdout metrics, with trade counts per fold. In-sample numbers may appear only labelled as such and never in a summary or score.
7. **Pass thresholds** are the `ValidationPolicy` fields (out-of-sample drawdown, profit factor, expectancy, minimum trades per fold and for the holdout), set and committed *before* the run; `validate_strategy` must return `PASS_FOR_HUMAN_REVIEW`.
8. **KEEP/PRUNE.** Run the consensus engine against the EA baseline (EMA/RSI/ATR) on identical datasets, folds and policy, and use `evaluate_feature_ablation` per voter (voter off versus on). A voter that does not earn a KEEP is pruned, not tuned.
9. **Robustness checks.** A second symbol or timeframe as a sanity check (never as a place to re-tune), spread-stress and slippage-stress reruns, and a trade-count floor so a handful of trades cannot pass.
10. **Sign-off.** Independent reviewer sign-off. A G3 pass never authorizes live trading, and the score moves only when evidence is recorded in the tracker.

A failure is a valid result. If the engine does not beat the baseline out of sample, it stays shadow-only or is deleted.

## 11. Mapping to MQL5 (phase 2)

Two stages, so the port is never a leap of faith:

- **Phase 2a — keep Python as the brain.** The model emits a proposal through the existing inbound command contract (`mgx/ea_command_contract.py`; the EA replies `WOULD_ACCEPT / WOULD_VETO` and never trades). No MQL5 voter code is needed yet, and the EA's own vetoes stay the last word.
- **Phase 2b — port to the single EX5.** Only after the voters survive the Python walk-forward.

| Python | MQL5 |
|---|---|
| `ClosedBars` | `CopyRates(_Symbol, tf, 1, n, rates)`: start shift is **1**, so the forming bar (shift 0) is never read. Evaluate once per new bar (`iTime(_Symbol, PERIOD_M15, 0)` change), not per tick. |
| EMA / ATR / RSI | `iMA`, `iATR`, `iRSI` handles read at shift 1, or hand-rolled arrays to match the Python simple-average convention exactly (parity test). |
| Voters | An `MGXVoter` struct per voter (stance, confidence, reason code) in a new `mt5/Include/MGX_Consensus.mqh`, compiled into the one EX5. |
| `news_window` | Reads a calendar CSV from the common Files folder; **no** `WebRequest`. The Python Control Center writes it; the EA treats a missing or stale file as BLOCK. |
| `dxy_correlation` | A DXY symbol in Market Watch (or a CSV); ABSTAIN when unavailable. |
| `spread_liquidity` | `SymbolInfoInteger(SYMBOL_SPREAD)` at decision time plus a ring buffer of recent spreads. |
| Aggregator / planner | Pure functions on arrays; sizing through the existing `OrderCalcProfit` path. |
| Risk Gate | The existing EA checks, run **after** the aggregator and before any order call. |
| Audit rows | `AuditEvent("CONSENSUS_VOTE", "voter=...;stance=...;reason=...")` with the event names above. |

Port rules: no change to `MGX_EXECUTION_BUILD_ENABLED`, `InpStartEnabled`, `InpAllowNewEntries`, the hedging-only `INIT_FAILED` check or PAUSED fail-closed behaviour; the dashboard may show votes but gets no new control that loosens anything; a Python-versus-MQL5 **parity test** (same bars, same votes) before anything else; the SHA-256 in `G2_WINDOWS_METAEDITOR_OPERATOR.md` is updated with the source change; a fresh G2 compile is required.

## 12. What phase 2 needs

1. Owner exports real XAUUSD M15/H1/H4 closed bars (plus DXY H1) with the closed-OHLC v2 exporter, and a dated calendar CSV. Decide how spread is captured (tester spread or a recorded series).
2. Run `mgx.consensus.shadow` on a **non-holdout** period for sanity only (vote distributions, no profit claims).
3. Commit the `ValidationPolicy` thresholds, fold layout and holdout cut before looking at results.
4. Build the trade-level simulator or tester harness that turns shadow decisions into closed trades for `validate_strategy`, with costs.
5. Run G3 (walk-forward, then holdout once), archive evidence, independent review.
6. Only on a passing G3: Phase 2a command-channel hand-off, then Phase 2b MQL5 port with parity tests and a new G2 compile; G4 supervised demo follows.

## 13. Limits of this model

- Eight voters built mostly from one price series are correlated; agreement is weaker evidence than it looks. This is the reason the walk-forward and the per-voter KEEP/PRUNE test exist.
- Thresholds (RSI bands, ATR ratios, session hours, spread limits, news windows) are starting points, not tuned values, and none was fitted to data.
- The SGB prop rules forbid automated-trading EAs; for an SGB account the reference gate always vetoes entries (monitor only).
- Unverified: any profitability, any win rate, and the "$1 to $40k in 72 hours" claim.

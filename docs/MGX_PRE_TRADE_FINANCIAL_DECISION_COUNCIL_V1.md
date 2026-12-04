# MGX Pre-Trade Financial Decision Council v1

**Status:** source implementation and deterministic tests proposed on a feature branch. Research-only. Not a licensed adviser, investment committee with legal authority, broker, exchange, or live execution service.

## Purpose

Before every candidate trade, MGX forms a scoped decision dossier and convenes sixteen specialist seats. The chart is only one evidence stream. Fundamental, macro, central-bank, technical, smart-money, quantitative, order-flow, news, positioning, broker-cost, capital and portfolio-risk evidence are considered alongside an adversarial challenge and synthesis review.

## Sixteen council seats

1. Chair — controls dossier completeness and agenda, not the outcome.
2. Macro economist — growth, inflation, employment, rates and cross-border transmission.
3. Central-bank specialist — policy decisions, guidance, balance sheets and event risk.
4. Fundamental FX analyst — relative currency valuation and balance-of-payments drivers.
5. Technical analyst — multi-timeframe trend, structure, levels and invalidation.
6. Smart-money analyst — liquidity pools, order blocks, fair-value gaps and sweep hypotheses.
7. Price-action analyst — candle/auction behavior, retests and failed breakouts.
8. Quantitative analyst — probability, regime, sample size, uncertainty and robustness.
9. Order-flow analyst — venue-specific volume/depth/flow where available; no invented consolidated FX book.
10. News/geopolitical editor — primary-source verification, timestamps, impact and correction tracking.
11. Sentiment/positioning analyst — measured positioning and sentiment, with source/method limitations.
12. Broker/execution analyst — exact legal entity, contract terms, spread, commission, swap, slippage and execution constraints.
13. Capital allocator — proposed risk budget and opportunity cost, without changing policy.
14. Portfolio risk analyst — aggregate exposure, correlation, leverage, drawdown and stress.
15. Adversarial critic — constructs the strongest counter-thesis and searches for falsifying evidence.
16. Synthesis judge — summarizes disagreement and evidence quality; cannot override risk veto.

The independent Risk & Audit Office remains outside the sixteen seats and reports directly to the owner. Its veto cannot be overruled by the chair, a vote, ARIAN PRIME or the synthesis judge.

## Per-trade lifecycle

`DISCOVER → OPEN_DOSSIER → FREEZE_SNAPSHOT → PARALLEL_RESEARCH → ADVERSARIAL_DEBATE → INDEPENDENT_RISK_REVIEW → COUNCIL_DISPOSITION → HUMAN_REVIEW → OUTCOME_EVALUATION`

1. Resolve canonical instrument, venue, contract and trading session.
2. Freeze a point-in-time data snapshot with UTC time, provider/source IDs, dataset ID and quality result.
3. Obtain all sixteen separate opinions. Every opinion carries a stance, confidence, rationale, evidence IDs, counter-evidence IDs, timestamp and conflict disclosure.
4. Reject missing seats, duplicate identities, missing evidence, undisclosed conflicts, invalid timestamps or look-ahead data.
5. Obtain a separate risk review from an identity outside both the proposer and all council seats.
6. Apply the deterministic decision policy.
7. Record the dossier and send eligible proposals to a human for a separate decision.
8. After the forecast horizon, compare each pre-registered member forecast with realized outcome; do not rewrite old forecasts.

## Decision policy

- All sixteen roles must be present, with unique member and identity IDs.
- Every opinion must disclose conflicts and cite evidence.
- Proposal market-data quality must be PASS and the proposal must not be expired.
- The independent risk review is mandatory, separate, evidence-backed and must PASS. Any hard flag, missing reviewer, identity overlap, risk mismatch or excess risk blocks the proposal.
- A BUY proposal needs at least 12/16 BULLISH opinions; a SELL proposal needs at least 12/16 BEARISH opinions. Average confidence among supportive votes must be at least 0.60.
- The threshold is deliberately not a simple majority. Missing/invalid information yields WAIT; insufficient support yields NO_TRADE.
- The chair and synthesis judge cannot waive a missing seat, data failure or independent veto.

Statuses: `READY_FOR_HUMAN_REVIEW`, `WAIT`, `NO_TRADE`, `BLOCKED_BY_RISK`.

**No output is an order instruction.** The module always returns `human_approval_required=true` and `execution_allowed=false`. It does not connect to a data provider, broker, MT5 terminal, account, model API, or external runtime.

## Member performance and learning

The module exposes a Brier score helper for pre-registered binary probabilities. Lower scores indicate better probabilistic accuracy. A future evaluation ledger should retain immutable pre-trade forecasts and post-horizon outcomes, report sample size and calibration by role, market regime and instrument, and keep a chronological holdout. No role should be promoted or weighted by a tiny sample; performance scores must not grant permissions or bypass risk.

## Data contract

The proposal records instrument/hall, side, timeframe, UTC snapshot and expiry, dataset/source/evidence references, quality status, proposer identity and proposed/policy risk percentages. Member opinions record unique identities, role, stance, confidence, rationale, evidence/counter-evidence, UTC time, conflict disclosure and probability for the proposal. Independent risk review records a separate reviewer, decision, time, reviewed risk amount/cap, hard flags and evidence.

## Limitations and remaining gates

- This is a deterministic Python reference module, not sixteen running AI agents.
- No live FX/crypto feeds, calendar, news, broker account or order book is connected.
- OTC FX does not have one consolidated global order book; order-flow claims must be venue-specific.
- The code does not persist dossiers or cryptographically authenticate identities. IDs supplied by callers are assertions, not proof of identity.
- No transactional, immutable or external audit ledger is provided here.
- The Brier helper is not a full performance database, calibrated model, or proof of edge.
- No live orders, account connections, credentials, paid services, hosting or domain are added.
- Before any future execution integration, require authenticated identity, signed scoped human approval, atomic replay-safe approval consumption, broker-side risk enforcement, reconciliation, independent security review, MT5 compilation/Strategy Tester and extended demo evidence.

## Test

```bash
python -m unittest mgx.tests.test_pre_trade_council -v
python -m unittest discover -s mgx/tests -v
```

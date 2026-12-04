# MGX Phase 2 — Offline Financial Intelligence Services

## Delivered scope

Phase 2 adds six deterministic, provider-neutral service capabilities in `mgx/phase2_services.py`:

1. **Asset Lifecycle Registry** — append-only state transitions: DRAFT → UNDER_REVIEW → ACTIVE, QUARANTINED and RETIRED. Activation requires independent legal review, data-rights verification and instrument-identity verification. Retired assets cannot be resurrected.
2. **Portfolio Exposure Aggregation** — reports gross long, gross short, gross stop risk and market-level exposure. Hedged long/short positions are not netted into a false low-risk figure.
3. **Scenario War Room** — applies explicit user-supplied shocks to positions, produces per-asset and aggregate PnL, and labels results as deterministic scenarios, never probabilities or forecasts.
4. **Liquidity & Execution Cost Lab** — transparent spread, round-trip commission, slippage and configurable market-impact estimate; participation threshold raises a review warning. No fill or execution is promised.
5. **Model Risk Registry** — model lifecycle RESEARCH → VALIDATION → SHADOW_ONLY → RETIRED. Out-of-sample, frozen holdout, leakage review, minimum sample, independent review, calibration and drawdown gates. There is deliberately no LIVE model state or automatic promotion.
6. **Research Library** — append-only research artifacts with unique source IDs, UTC as-of, explicit claims, limitations and SHA-256 content hash.

## Integration and boundaries

- Existing broker, data-quality, asset metadata, portfolio-risk guard, Strategy Arena, evidence ledger and governance registries remain authoritative in their existing domains.
- Phase 2 services are deterministic library primitives. They do not silently create live market facts, pull external data, or invent broker/provider observations.
- No external API, credential, hosted service, database, domain, VPS, paid subscription or account connection is added.
- No order routing, custody, settlement, payment, risk-limit mutation, public exchange operation or live trading is implemented.
- Research outputs are not investment recommendations. The system can return warnings and review-required statuses.

## Verification

Run:
```bash
python -m unittest mgx.tests.test_phase2_services -v
python -m unittest discover -s mgx/tests -v
```

Tests cover asset lifecycle gates and tamper-evident event chain, duplicate IDs and UTC, gross exposure under hedging, deterministic shock math, cost component aggregation and participation warnings, model promotion gates, independent review, no live model state, and append-only research provenance.

## Production gaps that remain

- Persistent concurrency-safe storage and authenticated actor identities are not implemented.
- Asset activation evidence must be supplied by real licensed/legal/data-rights sources; no such providers are connected.
- Liquidity and impact estimates need venue-specific observations and independent calibration.
- Scenario shocks are assumptions; they do not represent market probabilities.
- Model validation requires real point-in-time datasets, frozen holdouts, multiple-testing controls and independent review.
- The research catalogue is in-memory; its hashes are not a production immutable ledger.
- End-to-end API, dashboard, worker and MT5 adapter integration is a separate gated phase.
- MetaEditor compile, MT5 Strategy Tester, broker demo and production evidence remain outstanding.


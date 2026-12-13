# MGX chart and market-structure ownership / parity audit

Date: 2026-12-10

## Scope and baseline

This audit is based on `main` at `2d110531b7e86c02d0b372c0857632b3c213801c`. It is a static source review plus a deterministic parity test. It does not claim that all chart or market-structure capabilities are complete.

## Canonical responsibility boundaries

- `mgx/gfimac.py` is the canonical registry for the 20 financial-intelligence domains, their declared owner, evidence requirements, hard stops, and current state.
- `mgx/mieds.py` owns market-feed contract handling, quote validation/comparison, multi-timeframe assessment, currency-strength calculations, opportunity scoring/scanning, and opportunity lifecycle.
- `mgx/chart_geometry.py` owns descriptive chart geometry: confirmed pivots, trendline candidates, horizontal zones, line scoring, breakout classification, and geometry reports. It does not issue trade instructions.
- `mgx/market_structure.py` owns order-block candidates and its legacy market-structure/trendline research API. It is not a data provider or execution component.
- `mgx/account_survival.py` owns account profiles, ruleset-bound drawdown evaluation, account twins, sizing calculations, permission-gateway evaluation, payout eligibility, and multi-account risk aggregation. It does not connect to brokers or send orders.
- `mgx/pre_trade_council.py` owns the deterministic 16-seat evidence-bound council envelope and its independent risk review contract. It requires human review and has `execution_allowed=False`.
- `mgx/financial_intelligence_architecture.py` is the engine architecture/status registry; it is not itself proof that every engine is fully implemented.

## Confirmed overlap and safe treatment

Both `chart_geometry.py` and `market_structure.py` independently implement candle validation and confirmed-pivot detection. Their input dataclasses differ, so replacing one with the other immediately would break public interfaces and risk changing validation semantics.

The two pivot algorithms currently use the same confirmed-window rule: a pivot at index i is visible only after its right-hand confirmation window is available; equal extrema within the window are excluded; results are ordered by confirmation index, source index, and kind. The new parity tests compare their outputs across multiple deterministic price series, window sizes, data prefixes, and tied extrema.

Do not consolidate the candle dataclasses or delete either API until downstream callers and serialized schemas have been inventoried and a compatibility adapter plus migration tests exist. The parity test is a regression guard, not a declaration that both modules should remain duplicated forever.

## Explicit non-duplication rules

1. GFIMAC domain ownership remains authoritative; other modules may implement domain-specific calculations but must not silently create competing source registries.
2. MIEDS may consume validated market evidence and rank opportunities; it must not become a second source-of-truth owner for broker legal identity, account policy, or execution.
3. Broker evidence belongs to Broker Intelligence; account/ruleset and permission evaluation belongs to Account Survival / Prop Compliance; the execution observer remains read-only.
4. Council votes and agent opinions are evidence inputs, not substitutes for independent deterministic risk/compliance vetoes.
5. The architecture registry describes intended engines and implementation states; it must not be used as proof of deployment or runtime activation.

## Known integration gaps

- `mgx/market_structure.py` and `mgx/chart_geometry.py` still have parallel candle and pivot types; only pivot behavior is now guarded by parity tests.
- `mgx/gfimac.py` references multiple canonical owners across domains; each owner needs contract-level integration tests before any module consolidation.
- `mgx/mieds.py` declares 15 collector domains, while GFIMAC defines 20 intelligence domains. These are different taxonomies (input collection versus analytical domain) and must not be forced into a one-to-one mapping.
- `mgx/account_survival.py` and the portfolio-risk modules have related but distinct responsibilities; no shared risk calculation should be removed without call-site and numerical-equivalence tests.
- A successful Python test run does not establish MetaEditor compilation, Strategy Tester validity, live market-data connectivity, or operational readiness.

## Validation boundary

The added tests are standard-library `unittest` tests discoverable by pytest. They test pivot parity only. They do not prove profitability, absence of look-ahead in every downstream strategy, data-source validity, broker execution, or production readiness.

Trading execution remains disabled. No provider, external runtime, network access, paid service, broker adapter, EA behavior, or live order capability is added.

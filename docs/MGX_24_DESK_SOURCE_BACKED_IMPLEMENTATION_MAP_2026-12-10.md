# MGX 24-Desk Source-Backed Implementation Map

**Baseline:** `main` SHA `2d110531b7e86c02d0b372c0857632b3c213801c`  
**Purpose:** distinguish existing callable research capabilities from role blueprints and missing desk implementations.

## Status vocabulary

- `CALLABLE_PARTIAL`: at least one real deterministic callable exists, but the desk mandate/evidence contract is not fully covered.
- `SHARED_PRIMITIVE`: shared analysis capability exists; it is not a dedicated desk.
- `POLICY_ONLY`: a policy or role contract exists without a complete analysis/runtime implementation.
- `NOT_IMPLEMENTED`: no source-backed callable for the desk's core mandate was identified in the inspected source set.
- None of these statuses means an autonomous agent is deployed. The OMNIBRAIN source explicitly describes the desks as routing/role blueprints, not deployed staff.

## Desk mapping

| Desk | Existing source-backed callable(s) | Status | Missing capability / hard limitation |
|---|---|---|---|
| C01 Global Macro Economics | `mgx/economic_calendar.py:import_economic_calendar_csv`, `evaluate_event_risk`; `mgx/economic_forecast.py:summarize_consensus`, `score_forecasts` | CALLABLE_PARTIAL | No complete global macro model, cross-country scenario engine or verified forecast-provider coverage. |
| C02 Central Bank Observatory | Generic event/forecast functions in `mgx/economic_calendar.py` and `mgx/economic_forecast.py` | NOT_IMPLEMENTED as a dedicated desk | No dedicated central-bank policy/speech/balance-sheet parser, source dossier or rate-path model identified. Generic calendar functions do not satisfy this desk. |
| C03 Foreign Exchange Research | `mgx/mieds.py:load_quotes_from_phase3_journal`, `compare_quotes`, `assess_multi_timeframe`, `calculate_currency_strength`, `scan_opportunities` | CALLABLE_PARTIAL | Requires reviewed instrument identity, feed contracts and persisted point-in-time evidence; no live feed or universal universe scheduler. |
| C04 Digital Asset & Protocol Research | No dedicated digital-asset research callable identified | NOT_IMPLEMENTED | Canonical token/network/contract identity, chain/custody and protocol-economics evidence are absent from this desk path. |
| C05 Equities & Corporate Research | No dedicated issuer/filings/valuation callable identified | NOT_IMPLEMENTED | Official filing ingestion, corporate actions and issuer valuation are not established. |
| C06 Fixed Income & Sovereign Debt | No dedicated yield-curve/duration/credit callable identified | NOT_IMPLEMENTED | Instrument terms, curve snapshots and sovereign/issuer credit model are missing. |
| C07 Commodities & Precious Metals | Generic market primitives in `mgx/market_structure.py`; broker/instrument registry support is not a commodity curve model | NOT_IMPLEMENTED as a complete desk | Contract month, roll adjustment, inventories, carry and supply/demand evidence are missing. Do not equate XAUUSD technical coverage with commodity research. |
| C08 Indices & Cross-Market Benchmarks | No dedicated index composition/breadth/methodology callable identified | NOT_IMPLEMENTED | Constituents, index methodology and point-in-time breadth data are missing. |
| C09 Technical Structure & Price Action | `mgx/chart_geometry.py:build_geometry_report`, `build_trendline_candidates`, `detect_horizontal_zones`; canonical pivots; `mgx/market_structure.py:detect_trendlines` compatibility API | CALLABLE_PARTIAL | Technical geometry is deterministic research, not a complete multi-timeframe technical desk; line algorithms still differ and need consumer migration. |
| C10 Liquidity Mapping & Smart-Money Concepts | `mgx/market_structure.py:detect_order_blocks`; `mgx/market_surveillance.py:robust_price_volume_anomaly`, `scan_market_events` | CALLABLE_PARTIAL | OB candidates are rule-based and research-only; no verified institutional order-flow or full liquidity/sweep/imbalance evidence. |
| C11 Quantitative Science & Statistics | `mgx/strategy_validation.py:validate_strategy`; `mgx/economic_forecast.py:score_forecasts`; `mgx/omnibrain.py:brier_score` | CALLABLE_PARTIAL | No complete dependence, multiple-testing, broad calibration and cross-asset statistical research desk. |
| C12 Algorithmic & Systematic Research | `mgx/strategy_validation.py:validate_strategy`; `mgx/strategy_selector.py:select_strategy_for_review`; `mgx/offline_fill_simulator.py:simulate_trade` | CALLABLE_PARTIAL | Candidate selection is for human review; complete strategy orchestration, robust portfolio simulation and deployment lifecycle are missing. |
| C13 Fundamental Valuation | No dedicated cash-flow/issuer/protocol valuation callable identified | NOT_IMPLEMENTED | Valuation methods, assumption register, primary documents and downside scenarios are missing. |
| C14 News & Event Verification | `mgx/market_intelligence_board.py:analyze_symbol_snapshots` and private `_news_item`; `mgx/economic_calendar.py:import_economic_calendar_csv` | CALLABLE_PARTIAL | Snapshot-bound metadata validation exists; full original-source verification, corrections, rumor tracing and multi-source event adjudication are not complete. |
| C15 Geopolitical & Global Intelligence | No dedicated geopolitical scenario callable identified | NOT_IMPLEMENTED | Multi-source event timeline and transmission-channel scenario engine are missing. |
| C16 Behavioral Finance & Crowd Dynamics | `modules/risk_behavior_guard/guard.py:evaluate_trade` | CALLABLE_PARTIAL | Deterministic behavior-risk controls exist; no evidence-backed crowd sampling, positioning narrative or sentiment research desk. |
| C17 Capital Allocation Research | `mgx/account_survival.py:calculate_position_size`, `aggregate_multi_account_risk` | CALLABLE_PARTIAL | Account sizing/survival is not a portfolio allocation optimizer; opportunity-cost and cross-asset allocation scenarios are missing. |
| C18 Portfolio Risk & Stress Science | `modules/portfolio_risk_guard/guard.py:evaluate_portfolio`; `mgx/portfolio_currency_exposure.py:calculate_portfolio_currency_exposure`; `mgx/currency_exposure_risk.py:evaluate_currency_exposure_policy` | CALLABLE_PARTIAL | Native-unit FX exposure and portfolio guard exist; comprehensive correlation, tail stress and unified multi-account stress coverage remain incomplete. |
| C19 Liquidity & Execution Cost | `mgx/execution_lab.py:compare_brokers`; `mgx/offline_fill_simulator.py:simulate_trade`; `mgx/strategy_validation.py:total_cost` | CALLABLE_PARTIAL | Offline models require verified broker fee/quote evidence; no live execution-cost telemetry or market-impact model is established. |
| C20 Broker & Regulatory Due Diligence | `mgx/brokers.py:assess_broker`, `build_mt5_handoff` | CALLABLE_PARTIAL | Assessment is evidence-driven; automated regulator/legal-entity refresh and universal jurisdiction coverage are not established. |
| C21 Trader & Strategy Performance Research | No complete verified-trader-performance callable identified in inspected source set | NOT_IMPLEMENTED | Requires reconciled account trade history, accounting convention, survivorship/sample controls and risk-adjusted track-record analysis. |
| C22 Strategy Arena & Model Validation | `mgx/strategy_validation.py:validate_strategy`, `verify_strategy_validation_report`; `mgx/strategy_selector.py:select_strategy_for_review` | CALLABLE_PARTIAL | Walk-forward/holdout/cost validation exists as a callable path; full multi-strategy arena and automated independent validation operations are incomplete. |
| C23 Cybersecurity & Governance | Role/permission contracts in `agents/registry.yaml`; MT5 safety contracts and threat-model documentation | POLICY_ONLY | No complete deployed security agent, continuous security telemetry or autonomous security operations. |
| C24 Strategic Foresight & Scenario Planning | No dedicated foresight/scenario-tree callable identified | NOT_IMPLEMENTED | Scenario trees, signposts, trigger monitoring and contingency option analysis are missing. |

## Key findings

1. The 24 desks are not 24 autonomous agents. They are 24 role contracts coordinated by one OMNIBRAIN.
2. Existing callable modules should be reused; do not create a second technical, risk, data-quality or strategy engine just to populate desk names.
3. `C09` and `C10` can consume canonical geometry and structure primitives, but their research outputs still need desk-specific evidence envelopes.
4. `C18` must consume both portfolio exposure measurements and independent policy/account vetoes. Do not collapse account survival into currency exposure.
5. `C19` must remain evidence-bound; synthetic execution observations are fixtures, not broker telemetry.
6. `C23` currently has governance/policy evidence, not a deployed security runtime.
7. For every `NOT_IMPLEMENTED` desk, OMNIBRAIN must record unavailable coverage and return WAIT/NO_TRADE when the desk is required. A fixture or generic function must not be relabeled as a live desk.

## Runtime contract required before a desk can count as operational

Each desk needs all of the following before it can be marked operational:
- A source-backed callable module and pinned version.
- Explicit input schema with symbol/instrument, timeframe, as-of timestamp, source IDs, evidence IDs and dataset hash.
- Typed output schema with disposition, reasons, uncertainty, limitations and no execution authority.
- Unit and integration tests using deterministic fixtures plus point-in-time leakage tests.
- Runtime dispatch evidence, output/status journal event and failure/retry behavior.
- Independent review and risk/prop veto integration.
- A demonstrated path in the canonical Phase 3 journal; static desk definitions alone do not count.

## Remediation order

1. Map each existing callable to the correct desk and department without creating duplicate engines.
2. Add a registry validator that rejects desk assignments with no callable or missing evidence contract.
3. Route existing C03, C09, C10, C11, C12, C14, C16, C17, C18, C19, C20 and C22 capabilities through typed adapters.
4. Keep unavailable C02, C04-C08, C13, C15, C21 and C24 visibly unimplemented until real modules and evidence contracts exist.
5. Integrate every desk result into the one OMNIBRAIN decision envelope; never allow a desk to authorize EA execution.


## C14 source-verification boundary — follow-up audit

The existing `mgx.market_intelligence_board.analyze_symbol_snapshots` path validates a persisted GFIMAC snapshot, publisher metadata, symbol mapping and equality between the record event timestamp and `published_at_utc`. These checks establish a source-bound persisted observation, not independent publisher authentication or factual verification. The current `NewsItem` schema does not establish a distinct real-world event time, correction/supersession chain, rumor status, or corroboration by independent publishers.

A follow-up in Draft PR #242 changes the positive news status from `VERIFIED_PERSISTED_NEWS` to `SOURCE_BOUND_NEWS_UNVERIFIED` and exposes that limitation in the brief reasons. This is intentionally a downgrade in claim strength, not a new verification capability. C14 remains `CALLABLE_PARTIAL`; it must not complete an event-verification desk or authorize a trade until original-source identity, publication/event-time distinction, correction lineage and independent corroboration policy are implemented and tested. Exact-head CI for the follow-up is pending at this checkpoint.

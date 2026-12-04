# MGX Market Intelligence & Entry Discovery System (MIEDS)
**Version:** 1.0 architecture and deterministic research-contract baseline  
**Status:** Source implementation + contract tests; provider/runtime integration is partial  
**Operating mode:** offline/local research; no live orders or automatic signal execution

## 1. Mission and boundaries
MIEDS is the market-evidence collection, normalization, opportunity discovery and entry-mapping layer. It is not a second broker feed, indicator stack, geometry engine, risk engine, news provider or execution engine. It consumes verified data and existing MGX domain services, assembles a point-in-time opportunity dossier, and routes the dossier for independent review.

The MIEDS Python module implements provider-neutral contracts and deterministic primitives. It does not connect directly to a paid feed, web socket, broker account, MetaTrader terminal or economic calendar. A read-only adapter now consumes already-ingested `market_data_quote` events from the local Phase 3 journal (`load_quotes_from_phase3_journal`). It requires an explicit mapping for exact broker-server:symbol, canonical instrument, market kind, contract specification, source version and data-rights basis. This is a local journal bridge, not a live MT5 connection or continuous collector. An adapter may only be called implemented after its actual provider, rights, symbol coverage, timestamps, failure behavior and tests are documented.

## 2. Canonical reuse map
| MIEDS domain | Existing MGX authority | MIEDS responsibility |
|---|---|---|
| Price / tick / broker feed | `mt5/Experts/MGX_TITAN_FX_Collector.mq5`, `mgx/market_data_ingest.py` | source envelopes, freshness, cross-source comparison |
| OHLC / candle integrity | `mgx/market_structure.py`, `mgx/data_quality.py`, `modules/market_data_quality` | common quality verdict and point-in-time cutoff |
| Geometry / S&R / Fibonacci extensions | `mgx/chart_geometry.py` | consume geometry evidence; do not redraw it |
| Structure / OB | `mgx/market_structure.py` | consume BOS/OB candidates and evidence IDs |
| Risk / exposure / stress | `mgx/phase2_services.py`, `modules/portfolio_risk_guard`, `modules/risk_state_store` | call existing risk review; never duplicate account ledger |
| Prop compliance | `modules/ftmo_compliance`, `modules/risk_behavior_guard` | request account/program-specific rule verdict |
| Broker due diligence | `mgx/brokers.py`, `modules/broker_directory` | consume broker evidence; directory is not a broker approval |
| Council / adversarial review | `mgx/omnibrain.py`, `mgx/omnibrain_runtime.py` | structured 15-seat review packet; seats are blueprints, not active agents |
| Audit persistence | `mgx/phase3_runtime.py` | append lifecycle evidence via existing `analysis_run` event type |
| Strategy validation | `mgx/execution_lab.py`, Phase 2 model-risk lifecycle | only versioned, independently validated strategies are eligible |

No legacy subsystem is removed in this phase.

## 3. Global collection domains
The 15 collector domains are registered in `DATA_COLLECTOR_DOMAINS`: price, OHLC, ticks, spread, volume, sessions, economic calendar, central banks, fundamentals, currency strength, correlation, volatility, broker feed, historical data and news.

Every provider adapter must populate:
- provider/source ID and version; source rights basis;
- canonical instrument ID, venue/market type and contract specification;
- source generation time and local receive time, both UTC;
- timeframe / candle finality where relevant;
- quality verdict, completeness, latency, duplicate identity and payload hash;
- explicit data semantics (especially OTC tick volume versus exchange volume).

A missing rights basis, stale timestamp, future timestamp, invalid quote or incomplete record cannot pass the quality gate. Rejected observations are retained as diagnostics, not silently repaired.

### 3A. Local MT5 journal bridge
The existing read-only MT5 collector and explicit CSV importer remain the only first-stage edge path. MIEDS now exposes `load_quotes_from_phase3_journal` to consume their accepted `market_data_quote` events after verifying the Phase 3 journal hash chain. It does not read raw CSV or connect to a terminal. Every exact `broker_server:symbol` must be mapped by the caller to a canonical instrument, market kind, contract specification, source version and rights basis. Unmapped rows are skipped with an auditable reason. The bridge does not turn sampled timer quotes into a complete tick tape and does not claim a consolidated FX market.

## 4. Multi-source comparison
Quotes are comparable only when canonical instrument, market kind and contract specification match. SPOT_FX, FUTURES, CFD and exchange-traded spot are not interchangeable. The reference source is configured by instrument/market and evidence policy; it is never selected by whichever quote looks most favorable. MIEDS reports bid/ask ranges, maximum mid-price deviation in basis points, source IDs and rejection reasons. A comparison is not a consolidated global FX price: OTC providers can legitimately differ.

## 5. Currency strength
The baseline relative-strength primitive accepts same-horizon, source-backed, quality-PASS pair returns. It attributes pair return to base currency and the inverse return to quote currency, then averages available contributions. It is a transparent cross-sectional research measure, not a standardized commercial currency index. Missing pairs create coverage gaps; do not fill them with fabricated observations. USD index relationships and correlation require separately sourced series and contract mapping.

## 6. Market regime, structure, liquidity and geometry
MIEDS consumes existing market structure and geometry outputs. The current modules provide confirmed pivot and geometry candidates with point-in-time controls, but full regime classification, BOS/CHoCH/MSS coverage, liquidity sweep validation and all smart-money patterns are not certified complete. Every feature must preserve the bar index/time at which it became knowable. A pivot's confirmation time is later than its pivot time.

## 6A. Multi-timeframe point-in-time assessment
The MTF contract accepts per-timeframe bias observations with evidence IDs, source IDs, UTC as-of and candle-finality. It rejects future observations, unfinished candles, duplicate timeframe rows and instrument mismatches. It reports aligned and conflicting timeframes separately; no majority vote or synthetic consensus is produced. Required timeframe coverage gaps remain INSUFFICIENT_DATA.

## 7. Entry discovery and precision mapping
Registered pattern families: breakout, breakout retest, pullback, trend continuation, reversal, liquidity-sweep reversal, order block, FVG, S/R rejection, momentum, mean reversion, range rejection, MTF confluence and volatility expansion.

A pattern is only a candidate until it has explicit conditions, trigger, invalidation, expiry, supporting and contradictory evidence. The EntryMap contract requires actual supplied levels for entry zone, ideal entry, trigger, stop and one or more targets plus explicit transaction cost in price units. It validates directional consistency and computes cost-adjusted reward/risk. It does not invent levels, infer pip values, size positions or predict fills. Position sizing belongs to the existing account/currency-aware risk service.

## 8. Multi-timeframe and fundamental context
Canonical timeframe vocabulary: MN1, W1, D1, H4, H1, M30, M15, M5 and M1. Each timeframe report must include source, as-of, candle finality and role (context / setup / trigger). Conflicts remain visible; no forced consensus.

Macro/news inputs require an actual licensed or user-provided provider adapter. Events require release time, timezone-normalized timestamp, prior/forecast/actual provenance, revision status, affected currencies and uncertainty. Rumors/social posts are leads, not verified facts. No calendar/news collector is connected by this baseline.

## 9. Volume and order flow semantics
Each volume field must declare its market/source semantics. OTC FX tick volume is not total centralized market volume. Exchange volume requires venue/instrument contract provenance. Delta, cumulative delta, absorption and order-book imbalance require actual granular trade/order-book feeds and must remain unsupported where absent. VWAP/volume profile from proxy tick volume must be explicitly labeled proxy.

## 10. Opportunity scoring
The baseline score has ten dimensions with transparent fixed weights: regime 10, structure 12, liquidity 10, trigger 14, MTF 12, fundamental 8, volume 6, statistics 10, execution 8 and risk/reward 10. Each input is normalized 0..1. Missing any dimension produces `INSUFFICIENT_DATA`; weights are not silently renormalized. The baseline is explicitly `UNVALIDATED_BASELINE` until calibrated on point-in-time historical data, walk-forward and frozen out-of-sample samples. Score is not a win probability.

Hard gates override any numeric score: data reject, material conflict, no trigger, stale/unknown prop rules, risk veto, missing costs or strategy not validated. Scanner ranking must never downgrade these controls.

### 10A. Opportunity scanner baseline
`scan_opportunities` ranks only typed opportunity records whose snapshot is fresh and not future-dated, whose market data and entry map are valid, whose setup has not expired, whose risk/prop gates pass, whose trigger is explicitly confirmed and whose evidence has no declared material conflict. Vetoes and invalid data are rejected; stale snapshots, unverified prop rules, missing triggers and pending reviews remain in WAIT. Rankings are deterministic and labelled `CANDIDATE_FOR_HUMAN_REVIEW`; the scanner never authorizes execution. Since the current score is `UNVALIDATED_BASELINE`, ranks are research triage only, not probabilities or expected returns.

## 11. Supreme Entry Review Council
The 15 role blueprints are defined in `SUPREME_ENTRY_SEATS`. Each reviewer must provide evidence IDs, source timestamps, timeframe, uncertainty and dissent. Risk and Prop seats are independent gates, not advisory votes. The contrarian reviewer preserves a minority report. These seats are role contracts only; they do not mean 15 deployed AI agents.

## 12. Lifecycle and decisions
Lifecycle transitions are explicit and cannot skip data validation, analysis, trigger confirmation or risk review. Each event includes UTC timestamp, reason and evidence IDs. Lifecycle persistence uses the existing append-only Phase 3 journal and its `analysis_run` event family.

MIEDS final decision helper is deliberately conservative: it can return INSUFFICIENT_DATA, REJECT, NO_TRADE or WAIT. It never returns BUY/SELL execution instructions. Direction remains a field in the research opportunity; only a separate human-approved execution workflow could act on it.

## 13. Testing and release gates
Automated tests cover source provenance/freshness, explicit local journal adapter mappings, cross-market comparability, duplicate sources, cross-source divergence, currency strength, MTF conflicts/future/incomplete/unknown timeframes, missing score dimensions, cost-adjusted entry mapping, directional levels, scanner ranking and hard stops, lifecycle transitions, risk/prop veto precedence and idempotent audit persistence.

Still required before higher release status:
- real source adapters and data-rights review for each of the 15 domains;
- synchronized multi-timeframe replay and incomplete-candle tests;
- full entry-pattern tests and false-breakout/liquidity-sweep validation;
- no-look-ahead/no-repaint historical replay and point-in-time feature store;
- news/event blackout and spread/slippage stress tests;
- account currency, contract size, tick value, lot step and exposure-aware sizing tests;
- walk-forward, frozen holdout, out-of-sample and multiple-testing controls;
- load, restart, duplicate, failure-injection and recovery tests;
- trusted identity, independent D12/prop veto integration and owner approval.

## 14. Current implementation status
**Source implemented:** provider-neutral contracts, quote validation, same-contract multi-source comparison, explicit local MT5-journal-to-MIEDS quote bridge, relative currency-strength primitive, point-in-time MTF assessment, score completeness contract, entry-map validation, deterministic fail-closed opportunity scanner, lifecycle transition graph, 15 council seat blueprints and Phase 3 audit adapter.

**Reused, not duplicated:** market structure, chart geometry, data quality, MT5 local collector/importer, risk, broker, prop compliance, OMNIBRAIN and Phase 3 journal.

**Not implemented / not verified:** live data provider integrations, 15 functioning collectors, full macro/news feeds, full currency index suite, full regime engine, all liquidity/SMC detectors, all entry-pattern detectors, true order flow, opportunity scanner scheduler/UI, automated council agents, production risk/prop approvals, EA gateway execution and any real trading performance.

No market data, price, fill, account, provider connection or trading performance is fabricated. No production readiness is claimed.


## GFIMAC upstream evidence contract

MIEDS consumes standardized source and data envelopes from [GFIMAC](MGX_GLOBAL_FINANCIAL_INTELLIGENCE_MARKET_AWARENESS_CENTER.md). GFIMAC handles source registry, freshness, data quality and comparable-evidence conflict detection; MIEDS retains ownership of opportunity scoring, multi-timeframe assessment, entry maps, setup lifecycle and evidence packets. GFIMAC does not create entry signals or replace MIEDS validation. Conflicted or unverified inputs must not be represented as clean evidence.

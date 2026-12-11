# MGX Global Financial Intelligence & Market Awareness Center (GFIMAC) v1.0

## Mission and architectural boundary

GFIMAC is the common evidence and market-awareness layer for MGX. It standardizes source registration, data envelopes, point-in-time freshness, quality states, evidence conflict detection and deterministic fusion. It is not a new trading engine and does not replace existing domain owners.

- **GFIMAC** owns source/data contracts, evidence quality and cross-domain evidence-fusion contracts.
- **MIEDS** owns opportunity discovery, multi-timeframe assessment, entry maps, setup lifecycle and evidence packets.
- **OMNIBRAIN** owns research routing, desk orchestration, debate and forecast review.
- **Financial Intelligence** owns the 16-engine architecture and research gate.
- **Account Survival** owns account-specific Real/Prop policy, drawdown, margin, position sizing and trade-permission hard stops.
- **Broker Intelligence** owns broker/entity evidence and broker research.
- **Phase 3 journal** remains the shared local append-only/tamper-evident audit store.

No GFIMAC result grants execution permission. Any account/risk/prop veto remains final and non-overridable by research, council or scoring modules.

## Twenty canonical intelligence domains

| ID | Domain | Canonical owner | Current state |
|---|---|---|---|
| NEWS | Global News | GFIMAC | Contract only; no provider |
| PRICE | Price & Market Structure | MIEDS | Partial; local MT5 CSV importer and structure primitives |
| CURRENCY | Currency Strength | MIEDS | Partial; current baseline needs calibration |
| LIQUIDITY | Liquidity & Smart Money | MIEDS | Partial; candidate geometry only |
| VOLUME | Volume & Order Flow | GFIMAC | Contract only; no exchange-wide spot FX volume |
| CROSS_MARKET | Cross-Market | GFIMAC | Contract only |
| SESSIONS | Trading Sessions | GFIMAC | Partial; deterministic IANA/DST calendar and optional MIEDS scan gate; no official holiday feed or broker clock |
| BROKER | Broker Intelligence | Broker Intelligence | Partial; evidence rubric, no live broker measurement |
| VOLATILITY | Volatility | Analysis Units | Partial |
| CORRELATION | Correlation & Exposure | Portfolio Risk | Partial; account exposure buckets are not rolling correlation |
| POSITIONING | Positioning/COT | GFIMAC | Typed CFTC TFF Futures-Only row contract added; ingestion and source promotion remain disabled |
| OPTIONS | Options & Derivatives | GFIMAC | Contract only |
| GEOPOLITICAL | Geopolitical | GFIMAC | Contract only |
| SENTIMENT | Market Sentiment | GFIMAC | Contract only |
| SEASONALITY | Seasonality | Quant Research | Contract only |
| QUANT | Quantitative Research | Quant Research | Partial; OOS/WF proof incomplete |
| PROP | Prop Firm Intelligence | Account Survival | Partial; caller-supplied rule contract, no automated official-source monitor |
| PORTFOLIO | Portfolio & Multi-Account | Account Survival | Partial; offline account snapshots |
| EXECUTION | Execution Intelligence | Broker Intelligence | Partial; offline CSV analysis, no live fills |
| SECURITY | Security & Operational | Governance | Partial; no production identity provider |

A domain contract is not a connected collector, live data feed, staffed council seat or production-ready service.

### Trading-session calendar integration

`mgx/session_calendar.py` provides deterministic session evaluation using IANA time zones, UTC comparisons, versioned local schedules, optional explicit holiday dates and overnight windows. Ambiguous/nonexistent daylight-saving boundaries fail closed unless an ambiguous boundary has an explicitly selected fold. The SESSIONS domain is therefore PARTIAL, not live-connected: exchange holiday schedules, exceptional closures, broker server-clock mapping and continuously refreshed session feeds are not supplied.

MIEDS `scan_opportunities` accepts an optional `session_open_by_opportunity` mapping. When supplied, missing session status or a closed session routes the candidate to WAIT; values must be actual booleans. This is a caller-provided snapshot, not an automatically refreshed feed. Callers should build it from a versioned `evaluate_sessions` snapshot at the same point-in-time as the opportunity scan. Existing callers that omit the optional mapping retain legacy behavior; production workflows must explicitly supply session context before relying on session filtering.

## Unified data contract

DataRecord requires record/source/version identity, canonical symbol and asset class, category, event/receive/process UTC timestamps, timezone label, value, unit, quality state, confidence metadata, version, market scope and rights basis.

Validation enforces:
- UTC-aware timestamps and event <= receive <= processing order.
- finite JSON values (no NaN/Infinity or arbitrary objects).
- required provenance and explicit market scope.
- no claim of rights/official status when rights basis is unverified.

SourceContract records provider, HTTPS reference, categories, terms, cost class, quota reference, coverage, auth method, cadence and review/connection timestamps. Registration is not source verification. A source only becomes REVIEWED/CONNECTED through explicit reviewed metadata; this implementation does not independently authenticate the provider or establish contractual rights. Evidence fusion requires a registered source; absent or unknown source IDs are UNVERIFIED and excluded. Enum values, IANA timezone names, HTTPS URLs without embedded credentials and numeric conflict tolerances are validated strictly.

FreshnessPolicy is category-specific. There is deliberately no universal "live" threshold. Callers must provide category-appropriate age limits.

## Data quality and evidence fusion

Supported states: VALID, VALID_WITH_WARNING, STALE, INCOMPLETE, CONFLICTED, INVALID and UNVERIFIED.

assess_record checks timestamp order, freshness, source/category match, disabled/unreviewed source and rights/cost uncertainty. A source contract is mandatory for a record to pass; calling the assessor without a registered/reviewed source returns UNVERIFIED.

fuse_evidence:
- rejects missing policy, stale, future, incomplete, conflicted, invalid and unverified evidence;
- rejects all occurrences of duplicated record IDs;
- compares only matching symbol + asset class + category + unit + market scope;
- requires explicit per-category numeric tolerance for non-zero divergence tolerance;
- does not average or silently select between conflicting providers;
- returns WAIT_REVIEW_REQUIRED conflict records, rejected IDs and a deterministic evidence hash.

This is deterministic conflict detection, not a statistical truth oracle. Publisher independence, source ownership, market equivalence, contract metadata and rights still require external review.

## Integration and precedence

GFIMAC output is evidence input to MIEDS/OMNIBRAIN/financial research. It must not bypass:
1. Data-quality and point-in-time checks.
2. MIEDS opportunity/entry validation.
3. Independent portfolio and account risk controls.
4. Account-specific prop rules and the Account Survival trade-permission gateway.
5. Human approval and existing governance/veto rules.

GFIMAC does not duplicate the MIEDS scanner or Account Digital Twin. It does not write a second journal; shared audit integration remains the Phase 3 journal's responsibility.

## GitHub-only operating model

GitHub Actions runs deterministic tests and can package offline artifacts. It is not an always-on collector, streaming market-data service, scheduler or persistent runtime. Live data requires a separately approved, lawful provider and an actual runtime connection. No provider, API key, account credential, paid subscription, host or domain is added by this phase.

## Acceptance and tests

Dedicated tests cover the 20-domain registry, source validation, reviewed/unreviewed/disabled states, cost uncertainty, timestamp ordering, freshness, future data, finite JSON, source/category mismatch, duplicate IDs, explicit market scope, market-scope separation, cross-source time alignment, same-source time-series movement, conflict detection, deterministic hashes and warning propagation.

## Known gaps / next phases

1. Provider adapters and lawful licensing review (news, calendar, COT, options, sentiment and cross-market).
2. Durable versioned source catalogue and automated source health/heartbeat.
3. Calendar/session engine with IANA DST tests and broker-server-time mapping.
4. Full MT5 ingestion adapter with terminal evidence, not just CSV importer.
5. Exchange-volume and futures data adapters; label broker tick volume accurately.
6. Rolling, regime-aware correlation and portfolio aggregation with real positions.
7. News verification, event extraction and historical event replay.
8. Calibrated currency-strength normalization and coverage thresholds.
9. Full SMC/liquidity, volume profile, VWAP and order-flow validation.
10. Opportunity scanner scheduling, UI/reporting and replay.
11. Walk-forward, frozen holdout and independent out-of-sample validation.
12. Production identity, approval tokens, external protected backups and live broker adapters.

Until these gaps have evidence, domain states must remain PARTIAL or CONTRACT_ONLY. No live trading or execution is enabled.

---
# Normative master charter — GFIMAC v1.0

This section is the controlling requirement set for GFIMAC implementation and future changes. In a conflict between a convenience feature and a safety, provenance, account-isolation or data-rights rule in this charter, the safety rule prevails. This charter does not claim that unimplemented capabilities exist.

## 1. System mission and scope

GFIMAC is the common market-awareness and evidence plane for supported instruments across Forex, metals, indices, commodities and any additional asset class only after its contract, venue and data rights are registered. It serves Real, Prop and Demo research contexts, but it does not own or change account permissions. It supplies evidence to downstream MGX modules and is not an exchange, broker, custodian, data vendor or execution service.

The center must discover and register supported sources and instruments; ingest from authorized adapters; normalize identifiers, market scope, units, timestamps and contract semantics; validate provenance, rights, freshness, completeness and integrity; expose source disagreements; derive observations only where evidence exists; fuse compatible observations without hiding contradictions; deliver versioned evidence packages to MIEDS, OMNIBRAIN, Financial Intelligence, Broker Intelligence and Account Survival; preserve point-in-time replay; and measure data and analysis quality without future information.

## 2. Absolute invariants

- No source-less, timestamp-less, rights-unknown or semantically ambiguous record is promoted to trusted evidence.
- Event time, publication time, provider time, receive time and processing time remain distinct. UTC is canonical; original timezone and clock metadata are retained where available.
- Freshness is category- and use-specific. A record may be valid for historical research but stale for live decision support.
- Future-dated, malformed, incomplete, duplicate, stale, unlicensed or materially conflicted evidence is never silently repaired or selected.
- News, social posts, rumors, analyst opinions and official releases have distinct verification classes. Unverified claims are never presented as established facts.
- Provider quote differences are not automatically errors: venue, market, contract, feed and timestamp scope must match before comparison.
- OTC FX broker tick volume is not total centralized FX volume. Exchange volume, broker tick volume, futures volume and order-book depth must never be conflated.
- A quality PASS is not proof of truth, publisher independence, legal rights, market representativeness or broker connectivity.
- Numeric opportunity scores are not calibrated probabilities unless an independently validated calibration report explicitly establishes that status.
- A council majority cannot override missing evidence, independent veto, prop rules, account-risk hard stops or security controls.
- No GFIMAC component can place, modify, cancel or close an order; no GFIMAC output is execution permission.
- Real, Prop and Demo data remain account-isolated. Account-specific assumptions cannot leak between accounts.
- GitHub Actions is bounded CI/artifact infrastructure, not a continuous runtime, streaming collector, scheduler or live monitor.
- No paid service, provider, API, hosting, domain, account credential or external publication is activated without explicit human approval.
- Code/CI success never implies a live feed, verified broker connection, profitability or Production readiness.

## 3. Twenty domain charters and minimum evidence

The twenty domains below are canonical. Named owners remain accountable; GFIMAC does not duplicate their specialized engines.

| ID | Domain | Required intelligence | Minimum evidence and mandatory caveat |
|---|---|---|---|
| D01 | Global News | Breaking/scheduled news, central-bank decisions, inflation, employment, GDP, PMI, speeches, sanctions, conflict, energy and political events; classification, source verification, actual-vs-forecast, currency impact, market reaction and replay | Publisher/source ID, published and received times, original claim, verification class and affected instruments; rumors remain unverified |
| D02 | Price & Market Structure | OHLC/ticks, candles, trend, confirmed swing highs/lows, BOS/CHoCH/MSS candidates, breakout, false break, retest and reversal | Canonical instrument, venue/feed, timeframe, bar-finality, event/receive time, confirmation time and invalidation; no unconfirmed pivot as fact |
| D03 | Currency Strength | Major-currency relative strength/weakness, momentum, rotation, cross-pair comparison, divergence and exposure | Pair universe, base/quote mapping, return horizon, source coverage, sample count and as-of; missing pairs create warnings, never synthetic values |
| D04 | Liquidity & Smart Money | Buy/sell-side liquidity, equal highs/lows, sweep candidates, internal/external liquidity, order-block/breaker/mitigation candidates, FVG, imbalance, premium/discount and displacement | Price bounds, instrument/timeframe, detection and confirmation times, evidence IDs, invalidation and expiry; labels are hypotheses, not proof of institutional orders |
| D05 | Volume & Order Flow | Tick/exchange volume, profile, POC/VAH/VAL, HVN/LVN, VWAP/anchored VWAP, delta, cumulative delta, absorption and imbalance | Volume type, venue, contract, aggregation method and source; unsupported order-book/delta claims remain unavailable |
| D06 | Cross-Market | Gold/silver, crude/Brent, DXY, yields, equity indices, commodities and supported crypto; intermarket links and risk-on/off | Canonical contract and venue mapping, synchronized timestamps and return horizon; correlations are regime-dependent, not causal proof |
| D07 | Trading Sessions | Sydney, Tokyo, London, New York and overlap; opens/closes, ranges, volatility, liquidity, weekday and session statistics | IANA timezone, calendar version, DST handling, broker-server offset evidence and session definition version |
| D08 | Broker Intelligence | Spread, commission, swap, slippage, latency, rejection/requote, fill policy, lot/contract specs, leverage, margin, server time and legal entity | Exact legal entity/server/symbol, official dated specs or measured fills, sample count and measurement period; estimates are not live measurements |
| D09 | Volatility | ATR, historical/implied volatility when available, regime, expansion/compression, gaps, abnormal moves and clustering | Method, window, instrument, sampling, source and as-of; implied volatility requires an actual options source |
| D10 | Correlation & Exposure | Rolling/dynamic/regime correlation, currency net/gross exposure, concentration and breakdown | Pair universe, return frequency, window, sample count, missing-data policy and portfolio scope; caller-provided groups are not statistical correlation |
| D11 | Positioning | COT categories, commercial/non-commercial/non-reportable, open interest, long/short ratios and changes | Report period, publication time, retrieval time, source and contract; delayed reports are visibly delayed |
| D12 | Options & Derivatives | Expiry, IV, skew, risk reversal, put/call, OI, gamma exposure and expiry concentration | Venue, contract, expiry, strike/underlying mapping, units, source and timestamp; OTC and exchange derivatives cannot be conflated |
| D13 | Geopolitical | War/conflict, sanctions, elections, instability, energy, trade restrictions, supply chain and diplomatic events | Primary/secondary sources, event and publication times, country/region, verification class and scenario uncertainty |
| D14 | Sentiment | Retail ratios, surveys, fear/greed, news and institutional sentiment where available | Population, sample size, provider, methodology, sample time and coverage; sentiment alone cannot trigger a trade |
| D15 | Seasonality | Monthly/weekly/daily, weekday, month/quarter-end, holiday, session and event seasonality | Sample span/count, timezone/calendar, multiple-testing correction, out-of-sample status and uncertainty; in-sample pattern is not an edge |
| D16 | Quantitative Research | Distributions, expectancy, win rate, PF, drawdown, Sharpe/Sortino, risk of ruin, Monte Carlo, walk-forward, OOS, stability and overfit tests | Dataset hash, sample count, period, fees/slippage model, test protocol, frozen holdout and independent validation |
| D17 | Prop Intelligence | Official challenge/funded rules, targets, daily/max/static/trailing drawdown, trading days, consistency, news/weekend/overnight, EA/copy/hedging/grid/martingale, leverage, payout/refund/termination | Exact firm/entity/product/account phase, official reference, retrieved/reviewed/effective dates, version and reviewer; stale/unverified rules block |
| D18 | Portfolio & Multi-Account | Account registry, capital allocation, account and aggregate risk, strategy allocation, currency concentration, drawdown and survival | Independent account IDs/base currencies/rules, snapshot times, positions, valuation method and aggregation policy; never transfer rules between accounts |
| D19 | Execution Intelligence | Latency, slippage, spread, rejects, requotes, partial fills, fill quality, cost, market impact and duplicate prevention | Actual order/fill/quote evidence, broker/server, order ID, requested vs filled values and measurement window; simulated values are labelled |
| D20 | Security & Operations | Feed/API health, secrets, permissions, audit, errors, connection, clock, recovery, idempotency, backup/restore and fail-safe controls | Authenticated actor, event time, build version, audit reference and health evidence; secrets never enter source control or public logs |

## 4. Canonical record, source and observation contracts

Every ingested record retains globally unique record/event and idempotency IDs; source/provider/source/adapter versions; canonical instrument, asset class, venue, market type, contract and market scope; category, value, unit, precision and semantic definition; event/publication/receive/process times and timezone/clock metadata; quality/freshness/validation/verification states; rights basis and usage restrictions; confidence method/limitations; payload or dataset hash; schema version; and lineage to upstream records and derived features.

The Source Registry uses stable IDs and versioned revisions; it never silently overwrites history. Each source records official URL, terms, categories, coverage, cost class, quotas, cadence, authentication type, legal-use basis, reviewer/date, connection status, last success/failure, latency and error rate. Secrets are references to approved secret storage, never literal credentials. REGISTERED_UNVERIFIED is not trusted. CONNECTED requires measured connection evidence, not a manually asserted label. Provider onboarding must document rights, redistribution, retention and attribution requirements.

## 5. Freshness and synchronization policy

Each category has a versioned maximum age and allowed future-clock tolerance for each use class: historical, research-current, decision-current and execution-critical. There is no global freshness constant. A record stale for execution may remain useful in a historical report, but the use class must be stated.

Independent policies are required for tick, live quote, OHLC per timeframe, economic calendar, breaking news, central-bank release, COT, options, broker specifications, prop rules, account snapshots, execution fills, cross-market quotes and session calendars.

Synchronization tests cover provider clock skew; event/receive/process ordering; delayed and out-of-order arrival; candle open/close/finality and timeframe alignment; holidays, early closes, DST gaps/folds and broker-server timezone; stale heartbeat, disconnect and replay; and late revisions to economic releases, COT and official rules. Excess timestamp uncertainty yields WAIT or INSUFFICIENT_DATA.

## 6. Quality, integrity and contradiction policy

Quality checks include schema/type/unit, source and rights, timestamp sequence, duplicate/idempotency, missing fields, outlier/range, gap, stale/future, market-contract compatibility, cross-source divergence, clock skew and payload integrity. Required states are VALID, VALID_WITH_WARNING, STALE, INCOMPLETE, CONFLICTED, INVALID and UNVERIFIED. Rejected observations remain available as diagnostics with reason codes, never as clean evidence.

Contradiction detection distinguishes same-contract price divergence; unlike contracts that must not be compared; news claim versus price reaction; technical versus fundamental context; currency strength versus pair trend; volume proxy versus exchange-volume interpretation; opportunity quality versus broker cost/account risk; and council dissent versus independent veto. Each conflict names records, sources, time window, comparison key, tolerance/method and disposition. No majority vote, best-looking source selection or averaging can erase a material conflict. Material unresolved conflict blocks entry review.

## 7. Information fusion and derived intelligence

Fusion is allowed only after canonical instrument, venue, contract, unit, horizon and market scope are compatible. Every derived result records input IDs/hashes, algorithm/version, parameters, as-of time, missing inputs, confidence method and limitations.

Required fusion families are news+price reaction; fundamental+technical; currency strength+pair/correlation; liquidity+structure; volume+momentum; volatility+session; cross-market+currency; broker+execution; prop rules+account risk; and portfolio exposure+account risk. Fusion produces evidence bundles and conflict reports, not trade commands. Missing inputs remain missing; no synthetic observations or implicit score renormalization.

## 8. Opportunity and entry discovery boundary

MIEDS remains canonical owner of Global Opportunity Scanner, Precision Entry Discovery, Entry Evidence, MTF and entry scoring. GFIMAC provides normalized evidence and quality metadata only. MIEDS assesses symbols from a dated instrument registry, not an invented universal list. Research classifications include BEST_OPPORTUNITY, HIGH_QUALITY_SETUP, DEVELOPING_SETUP, WAITING_FOR_TRIGGER, REJECTED_SETUP and NO_TRADE. Each setup requires symbol/venue, family, direction hypothesis/timeframe, evidence and counter-evidence, as-of and quality, conditions, entry zone, trigger and confirmation source/time, stop/invalidation, targets, expiry/cancellation, cost model, account/prop compatibility and explicit abstention reasons. Missing price, trigger, cost or account rules are never fabricated. A score is not a probability without OOS calibration.

## 9. Account, broker and execution precedence

1. GFIMAC validates provenance, freshness, quality and market scope.
2. Domain owners generate research evidence.
3. OMNIBRAIN coordinates debate and dissent; it cannot grant permission.
4. Financial Intelligence validates strategy and evidence completeness.
5. Portfolio Risk and Account Survival independently evaluate account exposure, drawdown, margin, prop rules and emergency state.
6. D12 independent risk/security/audit veto can block any stage and cannot be overridden.
7. Only a separate authenticated human approval workflow may authorize a future sensitive action.
8. Any future execution adapter re-checks latest state immediately before action and uses idempotent order identity.

APPROVED from research/account review is not an instruction to trade. No automatic liquidation, order placement or account mutation is enabled. Emergency stop of new orders and emergency-close workflow are separate permissions.

## 10. Council, accountability and performance

Global Intelligence Council is a role charter, not a claim of 20 deployed AI agents. Its seats map to D01-D20. Each seat defines accountable owner, input/output schema, evidence minimum, dependencies, permissions, abstention rules, quality KPI, error budget, reviewer and audit trail.

Supreme Financial Council may return BUY, SELL, WAIT, REJECT, NO_TRADE or INSUFFICIENT_DATA as research labels only. BUY/SELL never means execution authority. The council cannot override D12, Account Survival, prop compliance, missing evidence or policy hard stops. Minority reports and unresolved dissent remain attached.

KPIs include source freshness/uptime, rejection/conflict rate, coverage, provenance completeness, forecast calibration, false-positive/negative rates, setup lifecycle quality, cost-estimation error, risk-gate false acceptance, replay reproducibility and incident recovery. Each KPI includes denominator and evaluation period.

## 11. Memory, replay and learning

Retain every opportunity, including untraded/rejected cases, with point-in-time inputs, data hashes, source versions, analysis version, reviewer/dissent, risk result, human disposition and subsequent outcome. Replay reconstructs only information available at decision time and guards against look-ahead, revised-data leakage, survivorship bias, future calendar knowledge, duplicate samples and multiple testing.

Adaptive learning proposes changes only. Promotion requires versioned data, frozen holdout, walk-forward, independent OOS, cost/regime stratification, calibration/drift checks, reproducible artifact hashes, independent review and explicit owner approval. Online self-modification and automatic live promotion are prohibited.

## 12. Security, privacy and operational resilience

Separate research from account-identifying and credential data; enforce least privilege and per-account boundaries. No passwords, API keys, access tokens, account numbers or private statements in source, public artifacts or logs. Secrets require explicitly approved secret storage; GitHub repository secrets do not create a permanent runtime. Every write needs authenticated actor, scoped permission, replay protection where applicable and audit attribution; actor_ref is not authentication. Backups need integrity verification, restore rehearsal, retention and protected off-device copies. A local hash chain is tamper-evident, not immutable against filesystem administrators. Feed failure, stale heartbeat, clock drift, partial outage, rate limit, malformed payload and restart fail closed for dependent current decisions. Recovery is idempotent and preserves rejected/late events. Every provider requires license, terms, privacy, quota, cost and security review.

## 13. GitHub-only deployment and runtime truth

GitHub is source control, documentation, tests and bounded CI artifacts. Actions cannot guarantee continuous collection, persistent always-on state, low-latency execution or uptime. A local MT5 terminal supplies data only while actually connected and running; CI cannot impersonate it. A future live adapter documents runtime/operator, credential custody, network assumptions, clock sync, health checks, reconnect/replay, rate limits, costs, rights, account isolation, monitoring, kill switch and owner approval. Until proven, states remain SPECIFICATION_READY, SOURCE_IMPLEMENTED or CI_TESTED, never LIVE_DATA_VERIFIED or PRODUCTION_VERIFIED.

## 14. Eight-phase delivery roadmap

| Phase | Scope | Exit evidence |
|---|---|---|
| P1 Data Foundation | source/instrument registry, schema, adapter interface, integrity, freshness, historical store, audit | schema/source tests, rights review, deterministic replay; no unverified source passes |
| P2 Market Intelligence | price/OHLC, structure, currency strength, sessions, volatility, rolling correlation | point-in-time fixtures, DST/clock tests, coverage and calibration report |
| P3 Fundamental & Alternative | news/calendar/central banks/geopolitical, sentiment, COT/positioning, options | verified provenance, publication-vs-retrieval times, event replay and license evidence |
| P4 Advanced Technical | liquidity/SMC, profile, VWAP, order flow, cross-market and chart geometry | confirmed/no-lookahead tests, real volume semantics and independent replay |
| P5 Account Intelligence | Real/Prop Guardian, Digital Twin, Risk Gate, broker, multi-account and payout | broker/account reconciliation, rule verification, drawdown/margin/connection tests |
| P6 Opportunity Discovery | scanner, entry, evidence, scoring, contradiction and councils | historical replay, false-break tests and independent risk/prop veto tests |
| P7 Research & Learning | backtest, walk-forward, OOS, Monte Carlo, replay and adaptive learning | frozen holdout, cost model, statistical review, reproducibility, no auto-promotion |
| P8 EA Integration | signal contract, MT5 adapter, permission gateway, demo/paper and controlled readiness | MetaEditor build, terminal/demo tests, same-artifact verification, signed human approval and independent release review |

Phases may run in parallel only with explicit dependencies. A later phase is not complete because its specification exists.

## 15. Standard Global Market Intelligence Report

Report: overall market state; key news/events; strong/weak currencies; DXY/gold/oil when supported; structure; liquidity; volume semantics; cross-market/correlation; volatility; sessions; broker conditions; event risk; opportunity classifications; supporting/opposing evidence; entry hypothesis/stop/targets only when sourced; reward/risk and cost; Real/Prop compatibility; council disposition; data quality/freshness; source references; uncertainty, limitations and abstention reasons. Unavailable sections explicitly say UNAVAILABLE, NOT_CONNECTED, STALE or INSUFFICIENT_DATA. Never fill gaps with fabricated estimates.

## 16. Capability state machine and progress accounting

Each capability has exactly one primary state: NOT_IMPLEMENTED, SPECIFICATION_READY, SOURCE_IMPLEMENTED, CI_BUILD_PASSED, CI_TESTED, HISTORICAL_DATA_TESTED, LIVE_DATA_VERIFIED, BROKER_CONNECTED, DEMO_ACCOUNT_TESTED, ANDROID_DEVICE_TESTED (only when applicable), PRODUCTION_VERIFIED or BLOCKED.

Transitions require evidence links and exact commit/build/data references. CI states require exact-head successful checks. Historical tests require identified datasets and reproducible reports. Live/broker/demo states require actual connected-session evidence. Production requires independent sign-off, security, recovery and operational readiness. Progress is based on capability evidence, not role count, files, lines of code or planned features.

## 17. Acceptance matrix and mandatory test suites

Data: source validation, rights state, timestamps, clock skew, category/use freshness, schema/unit, completeness, duplicate/idempotency, outliers, gaps, source conflict, unlike-contract separation and deterministic hashes.

Market: OHLC integrity, candle finality, tick sequencing, spread, symbol/contract mapping, MTF sync, confirmed pivots, no-lookahead/no-repaint, session/DST, volume semantics, correlation sample stability and cross-market sync.

Fundamental: publisher verification, event vs publication/retrieval, revisions, actual-vs-forecast provenance, rumor classification, geopolitical claim provenance and historical replay.

Intelligence: currency coverage, regime, liquidity/SMC confirmation/invalidation, order-flow source scope, sentiment sample scope, positioning release lag, options mapping and seasonality OOS.

Trading research: trigger confirmation, expiry, stop/target direction, false breakout, transaction costs, spread/slippage/commission/swap, R:R, strategy validation, walk-forward, holdout and multiple-testing controls.

Accounts: daily/max/static/trailing drawdown, equity/balance, reset timezone/DST, floating P&L, margin, correlated exposure, official prop restrictions, payout eligibility, emergency lock, multi-account isolation and broker disconnect.

Reliability/security: provider failure, rate limits, credential leakage scan, permission denial, duplicate events/orders, out-of-order data, restart/recovery, backup restore, audit-chain verification, idempotency and concurrency.

No phase is accepted until relevant tests pass on the exact candidate commit and material limitations are documented.

## 18. Change control and compatibility

This document is the GFIMAC master charter. Module docstrings, README summaries and phase documents remain consistent with it. Every new provider, field, domain, adapter or algorithm requires a versioned contract and migration note. Canonical IDs, units and time semantics cannot change without compatibility/replay tests. Do not create a second source registry, feed, opportunity scanner, broker registry, account twin, risk ledger or audit journal. Safety-critical changes require independent D12 review and explicit owner approval. Breaking schema changes require version bump and migration tests. Diverged branches are not auto-rebased or merged. No PR is merged and no live capability enabled without explicit user authorization.

## 19. Current release declaration

Current GFIMAC baseline is an offline source/data/evidence contract implementation with a 20-domain registry, deterministic freshness and evidence-fusion primitives, tests and documentation. It does not connect 20 collectors or any global provider. News, calendar, COT, options, sentiment, geopolitical and exchange-volume feeds are not connected. Session engine, full cross-market analytics, rolling correlation, full SMC/order flow, scheduled global scanner, live council agents, provider health monitoring and persistent runtime are not certified complete. Live broker/MT5 connection and live execution are disabled.

The next step is to strengthen shared data/identity contracts and deterministic historical replay, then implement only approved, lawful adapters with measurable test evidence. Prefer NO_TRADE or INSUFFICIENT_DATA over fabricated completeness.


## P1 data foundation — instrument registry and historical replay increment

The implementation in `mgx/instrument_registry.py` adds a canonical instrument contract with explicit asset class, instrument type, venue, market scope, broker symbol, currency mapping, price increment, pip size, contract/lot specifications, quote unit, IANA venue timezone, session-calendar ID, contract version and status. Duplicate canonical IDs and duplicate venue/market/broker-symbol mappings fail closed. Unknown mappings are never guessed. Decimal specifications are validated as finite positive values. No default live symbol universe is asserted.

The same module adds deterministic point-in-time replay. A record is eligible only when its event, receive and processing timestamps are all at or before the requested replay time. Eligible records are sorted deterministically and passed through the existing GFIMAC source, freshness and evidence-fusion contracts. Replay output contains eligible record IDs, evidence status and stable evidence/snapshot hashes. This prevents future and late-arriving data leakage in the replay contract.

CI adds a dedicated suite for registry uniqueness, mapping resolution, contract validation, stable snapshots, late-arrival/future exclusion and deterministic replay. These tests use synthetic fixtures only; they do not prove historical market-data coverage or a profitable strategy.

**Boundary:** this increment is source implementation pending exact-head CI. It is not a connected instrument master, official broker specification catalogue, historical database, scheduled pipeline, live data adapter or production replay service. Provider rights and actual contract specifications must be reviewed before a real instrument/source is registered.


### CFTC TFF Futures-Only typed evidence boundary

- `mgx/cftc_positioning.py` defines a typed, fail-closed record for one CFTC TFF Futures-Only market row.
- The report-period date, separately evidenced publication timestamp, retrieval timestamp and processing timestamp are distinct required fields; the normalizer never infers publication time from the Tuesday report-period date.
- Positioning counts are required, non-negative integers with a fixed schema. Missing, fractional, negative or boolean values are rejected.
- The record is explicitly scoped to listed futures. It cannot claim live OTC spot FX coverage or complete market-report coverage, and it performs no symbol mapping.
- This is a normalization/validation contract only. It does not fetch data, verify publication evidence, mark CFTC CONNECTED/TESTED, persist to GFIMAC, feed MIEDS, or generate a trade signal. Terms review, publication evidence, market mapping, complete report retrieval and a governed ingestion adapter remain outstanding.


### CFTC positioning — append-only audit journal boundary

- `mgx/cftc_positioning_journal.py` adds an explicit persistence boundary from a validated CFTC TFF Futures-Only row to the existing Phase 3 append-only journal.
- Event identity is deterministic for the source, dataset variant, market name and report-period date. An exact retry returns the original event; a changed payload for the same identity raises an idempotency conflict instead of overwriting history.
- Journal payloads are labelled `AUDIT_EVIDENCE_ONLY` and `UNVERIFIED`; they explicitly set GFIMAC ingestion, MIEDS eligibility, trade signal and execution authority to false.
- The journal timestamp uses the already supplied processing timestamp. The caller-supplied actor reference is attribution only, not authenticated identity or approval.
- This is not a GFIMAC `DataRecord`, source-health success, provider connection, complete historical replay, futures-to-spot mapping or market signal. CFTC legal/data-rights review and independently verified publication evidence remain prerequisites for any future promotion.
- Dedicated tests cover append-only audit labeling, exact retry deduplication, changed-row conflict, distinct report periods and actor-reference validation.

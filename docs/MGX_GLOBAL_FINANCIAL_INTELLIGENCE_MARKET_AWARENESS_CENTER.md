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
| SESSIONS | Trading Sessions | GFIMAC | Contract only |
| BROKER | Broker Intelligence | Broker Intelligence | Partial; evidence rubric, no live broker measurement |
| VOLATILITY | Volatility | Analysis Units | Partial |
| CORRELATION | Correlation & Exposure | Portfolio Risk | Partial; account exposure buckets are not rolling correlation |
| POSITIONING | Positioning/COT | GFIMAC | Contract only |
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

assess_record checks timestamp order, freshness, source/category match, disabled/unreviewed source and rights/cost uncertainty.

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

Dedicated tests cover the 20-domain registry, source validation, reviewed/unreviewed/disabled states, cost uncertainty, timestamp ordering, freshness, future data, finite JSON, source/category mismatch, duplicate IDs, market-scope separation, conflict detection, deterministic hashes and warning propagation.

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

# MGX Global Market Council Network

**Document status:** architecture proposal added to the repository; not an implementation or activation record.
**Release posture:** research-only. Live execution remains disabled.

## 1. Purpose

Define a scalable, auditable council for every supported Forex pair and a separate council for each of the top 100 eligible crypto assets. Councils produce asset-specific research. Shared services provide data, news, quant methods, trader-performance research, risk controls, and independent challenge.

A council is a logical responsibility boundary, not a requirement to run seven independent LLM instances. Specialist services may be shared; every asset still has its own identity, evidence set, decision history, metrics, and accountable council record.

## 2. Scope and asset universe

### Forex

- Discover instruments from explicitly configured, permitted broker/provider symbol catalogs.
- Preserve provider symbol, canonical pair, base/quote currencies, contract specification, trading session, timezone, price precision, tick size/value, lot step, minimum size, and source timestamp.
- Include majors, minors/crosses, and exotics only when a real provider instrument and valid market data exist.
- Do not invent unavailable pairs, synthesize prices, or merge materially different broker contracts.
- Treat restricted, non-convertible, indicative, offshore, and onshore currency rates as distinct instruments/markets.

### Crypto top 100

- Build the eligible universe from a selected, documented market-cap ranking provider at a recorded UTC snapshot.
- Default eligibility: unique canonical asset identity, active spot market(s), supported quote currency, reliable price/volume observations, and minimum liquidity/data-quality thresholds.
- Exclude or separately quarantine wrapped duplicates, bridged representations, duplicate tickers, suspicious wash-volume assets, inactive assets, and assets with unresolved identity.
- Record rank, market cap, circulating-supply source, provider, snapshot time, chain, contract address, and venue-specific symbols.
- Keep stablecoins and wrapped/staked assets, but apply specialized risk models; do not compare their directional forecast metrics blindly with volatile assets.
- Refresh the top-100 snapshot on a scheduled cadence, retain historical membership, and never delete delisted/removed assets from research history.
- The exact 100 members are data-driven and must not be hard-coded as a timeless list.

## 3. Asset council contract

Each Forex pair and each eligible crypto asset receives one logical council with these seven seats:

1. Council lead / research owner.
2. Fundamental and macro specialist (adapted to protocol/token fundamentals for crypto).
3. Technical and market-structure specialist.
4. Quantitative/statistical specialist.
5. News, event, and sentiment specialist.
6. Liquidity, venue, and execution-risk specialist.
7. Independent critic / evidence reviewer.

Specialized crypto council adaptations:
- Stablecoins: peg integrity, reserves/disclosures, issuer, redemption, venue and depeg risk.
- DeFi/protocol tokens: governance, smart-contract/security incidents, TVL quality, token unlocks, emissions, concentration and protocol revenue.
- Layer-1/Layer-2: validator/sequencer health, network activity, bridge exposure, unlocks and ecosystem concentration.
- Wrapped/staked assets: custodian/bridge, redemption, slashing, depeg and liquidity risks.
- Meme/newly listed assets: concentration, insider allocation, contract controls, liquidity exit capacity and manipulation risk.

Each council output must include: asset ID, venue/instrument, timeframe, UTC as-of time, source IDs, data-quality status, bullish/base/bearish scenarios, evidence for and against, confidence with calibration status, invalidation conditions, event risks, liquidity/cost assumptions, risk flags, no-trade conditions, reviewer result, and immutable run ID.

## 4. Shared global services

- Asset registry and symbol resolver.
- Point-in-time market-data ingestion and quality validation.
- News/source registry, claim-level provenance, translation and correction tracking.
- Macro calendar and central-bank event service.
- Cross-asset graph and correlation/regime analysis.
- Trader track-record verification and trade-DNA research.
- Strategy research, backtest, walk-forward, out-of-sample and shadow-trading lab.
- Portfolio exposure, concentration, liquidity, leverage and drawdown aggregation.
- Scenario/stress testing and crisis early warning.
- Explainability, debate, independent challenge and audit evidence vault.

Shared services must not cause one asset's evidence or decision state to leak into another asset's council. Cross-asset inputs must be explicitly referenced and time-aligned.

## 5. Decision workflow

DISCOVER -> IDENTIFY -> INGEST -> VALIDATE -> ANALYZE -> DEBATE -> RISK REVIEW -> PUBLISH RESEARCH -> SHADOW TRACK -> PERIODIC AUDIT.

- Missing, stale, future-dated, contradictory, or untraceable critical data fails closed.
- The bullish, bearish, and independent-critic views are recorded separately; majority vote is not a substitute for evidence.
- A final report may be HOLD / NO-TRADE / INSUFFICIENT-EVIDENCE.
- News is not a standalone trade instruction.
- No council can raise account or portfolio risk limits.
- No agent may place, amend, cancel, or close a live order.

## 6. Scoring and evaluation

Council quality is measured independently of realized profit:
- Forecast calibration and proper scoring rules.
- Evidence provenance and data freshness.
- Robustness across regimes and timeframes.
- Risk identification and quality of no-trade decisions.
- Reproducibility and explanation quality.
- Out-of-sample stability and strategy decay detection.
- Audit findings, correction latency, and unresolved incidents.

Do not rank councils on win rate or headline return alone. Report sample size, uncertainty intervals, costs, slippage, spread, funding, swap, commissions, and selection bias. Avoid survivorship, look-ahead, leakage, multiple-testing and overfitting. Maintain a frozen holdout set.

## 7. Governance and safety

- Research-only by default; live execution flag remains false.
- Human approval is required for any future live-trading enablement, account connection with sensitive permissions, risk-limit change, external publication, paid data subscription, or irreversible action.
- Prefer read-only data credentials; never store broker passwords, withdrawal permissions, private keys, or exchange signing secrets in this system.
- Separate tenant/account data and apply least privilege.
- Keep append-only audit events for data ingestion, model version, prompt/config version, decisions, reviewer changes, and approvals.
- Back up databases before migrations and test restore.
- Respect provider terms, API quotas, privacy, licensing, and jurisdictional restrictions.
- No fabricated prices, trader records, exchange listings, volume, fills, or performance claims.

## 8. Audit plan and acceptance gates

### Architecture audit
- [ ] Every instrument maps to one canonical asset identity and provider-specific instrument identity.
- [ ] No duplicate councils for aliases or broker suffixes.
- [ ] Each council has all seven logical seats and an independent reviewer.
- [ ] Council outputs satisfy a versioned schema and include provenance/time.
- [ ] Shared services are read-only to council decision state unless explicitly authorized.

### Data audit
- [ ] Freshness, missing bars, duplicate timestamps, out-of-order bars, future timestamps, OHLC integrity, spread/volume anomalies and gaps are tested.
- [ ] Crypto venue prices and volumes remain venue-specific; no unverified aggregation.
- [ ] FX provider contract specs and suffix mappings are verified.
- [ ] Top-100 membership has a reproducible snapshot and eligibility report.
- [ ] Delisted assets and historical membership remain queryable.

### Research audit
- [ ] Chronological train/validation/holdout separation.
- [ ] Walk-forward and out-of-sample evaluation.
- [ ] Realistic spread, commission, swap/funding, slippage and market impact.
- [ ] Look-ahead, survivorship, leakage, overfitting and multiple-testing checks.
- [ ] Benchmarks and baselines recorded.
- [ ] Forecast calibration and confidence intervals reported.

### Risk/security audit
- [ ] Per-asset, per-venue, per-strategy, account and portfolio exposure aggregation.
- [ ] Gross exposure and correlated stress tested; hedges are not assumed to eliminate risk.
- [ ] Stale-data and provider-outage fail-closed behavior tested.
- [ ] Persistent circuit breakers and emergency stop tested across restart.
- [ ] RBAC, authentication, secrets handling, audit retention, backup/restore and tenant isolation reviewed.
- [ ] No live order path exists; execution remains disabled.

### Release gates
1. Architecture documented.
2. Registry and schemas implemented.
3. Data adapters verified.
4. Council orchestration and audit trail tested.
5. Research validation passed.
6. Shadow operation completed.
7. Independent security and risk review passed.
8. Explicit human approval for any later scope expansion.

A gate cannot be marked passed based on documentation alone. Attach test artifacts and reviewer evidence.

## 9. Implementation sequence

Phase A: canonical asset registry, FX symbol discovery, crypto top-100 snapshot, schema and provenance.
Phase B: shared data-quality/news/macro services and per-asset council records.
Phase C: council debate, critic, audit vault and dashboards.
Phase D: strategy research, trader track-record analysis, portfolio simulation and stress lab.
Phase E: shadow operation, independent review and remediation.

Do not create 700+ always-on agents. Start with reusable specialist services and deterministic per-asset council contexts. Scale compute only after measured workload and acceptance tests justify it.

## 10. Repository baseline audit (README and current docs)

The repository currently describes a development scaffold, not a production trading system. It already documents:
- research-only Master Brain and specialist registry;
- market-data quality checks and news-analysis scaffolding;
- portfolio risk preview and persistent risk ledger;
- closed-trade memory and walk-forward reporting;
- strategy and XAUUSD research components;
- explicit execution-disabled boundaries.

Documented gaps that this council design does not magically resolve:
- no verified live market-data/news/calendar provider connection;
- no complete broker/exchange execution integration;
- no trusted reconciled closed-trade history source;
- no proof that every FX pair or top-100 crypto asset is currently ingested;
- no production security/deployment sign-off;
- no evidence of deployed per-asset councils or autonomous agents.

Therefore this change is a design baseline only. Existing release blockers remain open until implemented and independently tested.

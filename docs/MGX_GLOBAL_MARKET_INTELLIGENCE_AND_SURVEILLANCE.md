# MGX Global Market Intelligence & Suspicious-Activity Surveillance

Status: research design, deterministic local rule engine and curated official-source catalogue; not a licensed surveillance service, not an institutional order-flow feed, and not a finding of market abuse. The catalogue entries remain REGISTERED_UNVERIFIED and no provider is connected.

## 1. Authoritative source hierarchy

Use the original publisher/regulator first. Record source ID, exact dataset/document, publication timestamp, observation period, revision, instrument coverage, methodology, rights, and whether values are reported, estimated or delayed. Never silently substitute a secondary vendor.

| Priority | Source | Use | Important limits |
|---|---|---|---|
| A1 | BIS / Global Foreign Exchange Committee — FX Global Code | Market conduct, execution, information sharing, risk and compliance benchmark | Principles, not a feed of bank orders or a substitute for local law |
| A1 | CFTC — Commitments of Traders (COT), Traders in Financial Futures (TFF) | Weekly aggregated futures/options positioning, including Dealer/Intermediary, Asset Manager/Institutional, Leveraged Funds, Other Reportables and Nonreportables | Not real-time; not spot FX; not named banks; not individual trader positions |
| A1 | CFTC — Bank Participation Report (BPR) | Monthly aggregated long/short futures positions of US and non-US bank groups | Aggregate bank groups, not named banks, client flow or live OTC spot positions |
| A1 | CFTC Market Surveillance Program / enforcement orders | Surveillance typologies, official cases, large-trader and market-integrity context | Enforcement cases are examples, not real-time signals |
| A1 | ESMA / EU Market Abuse Regulation (MAR) and national competent authorities | Market-abuse framework and official guidance/enforcement | Applicability depends on instrument, venue and jurisdiction; legal review required |
| A1 | FCA enforcement and market-monitoring publications | Control failures, suspicious trading and surveillance governance | Case facts should not be generalized into claims about other firms |
| A1 | IOSCO reports and standards | Cross-market surveillance and post-trade control principles | Supervisory guidance, not raw transaction data |
| A2 | Official central-bank releases, statistics and speeches (Fed, ECB, BoE, BoJ, SNB, BoC, RBA, RBNZ, PBoC) | Macro policy, rates, reserves and official intervention statements | Statements and public statistics do not expose proprietary dealing books |
| A2 | Official exchange/venue data and rulebooks (CME, ICE, LSEG FX venues where available) | Listed futures/options volume, open interest, order/trade events where licensed | Exchange derivatives are not the whole OTC spot FX market |
| A2 | SEC EDGAR 13F and public fund letters/filings | Publicly disclosed holdings and documented investment approach | 13F is delayed, covers specified US securities, omits many exposures and is not an FX positioning feed |
| A3 | Peer-reviewed research and named manager interviews/letters | Testable strategy hypotheses and historical context | Require independent replication; never treat marketing material as verified performance |

### Source acceptance gates

- Primary official URL and document/dataset identifier must be stored.
- Record published_at_utc, observation_period_end, received_at_utc, revision, coverage, units, methodology, rights_basis, and delay_class.
- Distinguish publication date from observation date. COT must not be shown as live intraday positioning.
- Reject stale, revised-without-lineage, out-of-coverage, unit-ambiguous, rights-unknown, or conflicting records.
- Two sources are not independent if they redistribute the same underlying feed.
- Never put credentials, licensed raw data, private client information or bank-confidential data in GitHub or CI artifacts.
- A source is not CONNECTED because a URL exists or CI passes.

### Offline CFTC TFF evidence persistence (2026-12-08)

- `mgx/cftc_tff_import.py` parses the official TFF Futures-Only CSV export (Socrata dataset `gpe5-46if`).
- `mgx/cftc_tff_store.py` stores the imported report in the existing local Phase 3 append-only SQLite journal. The raw SHA-256 determines the event ID and idempotency key; re-importing the same bytes does not create another journal event.
- The source contract is registered as `REGISTERED_UNVERIFIED`, with no success health observation. GFIMAC therefore sees `SOURCE_UNREVIEWED`; this artifact cannot qualify as accepted evidence or clear MIEDS.
- The journal event stores all aggregate snapshots, dataset identity, report dates, import timestamp, byte hash and explicit limitations. The journal's local hash chain is tamper-evident but not externally anchored; it is not production-grade immutable storage.
- The import timestamp is not the CFTC publication timestamp. No publication-time attestation, signed download proof or automated fetch is implemented.
- CFTC TFF is weekly futures positioning, not live OTC spot FX or named-bank positions. No named-bank attribution, forward-fill, trading signal or execution permission is produced.
- The persistence adapter caps one journal event at 5,000 snapshots to avoid oversized local events. Larger imports must be split and independently manifested before support is expanded.

### Offline CFTC Bank Participation Report (BPR) intake (2026-12-08)

- `mgx/cftc_bpr_import.py` parses an operator-supplied pipe-delimited text rendition of the official monthly CFTC BPR table. The official publication is an HTML report; this first version does not fetch the page, scrape HTML, or schedule downloads.
- The parser keeps the monthly as-of date separate from the local import timestamp and preserves the exact input bytes' SHA-256. It emits only the U.S. Banks and Non-U.S. Banks aggregate rows; the combined total row is used for arithmetic consistency checks and is not emitted as a third cohort.
- It validates the 8-column row contract, row limits, UTF-8, report/import dates, bank group labels, numeric counts, percentages, open-interest bounds, duplicate group rows, market grouping, and the published combined long/short totals.
- A blank bank count is preserved as unknown, not zero. No individual bank names, identities, or proprietary dealing positions are represented.
- The report remains `UNVERIFIED_IMPORT`, `NO_TRADE`, and `execution_allowed=false`. The raw hash proves byte identity only, not CFTC authenticity or publication time. No source-health success, MIEDS clearance, symbol mapping, or signal is created.
- `mgx/cftc_bpr_store.py` persists the parsed monthly report into the local Phase 3 SQLite journal using a SHA-256-addressed event and idempotency key. Its source contract remains `REGISTERED_UNVERIFIED`; no health-success observation is created and the event cannot clear MIEDS. Percentages are stored as decimal strings to preserve exact decimal representation.
- CFTC BPR is monthly aggregate positions in reportable futures markets, not live OTC spot FX or a bank's complete portfolio. It must remain distinct from weekly TFF and from the CFTC options report. See the [official BPR index](https://www.cftc.gov/MarketReports/BankParticipationReports/index.htm) and [explanatory notes](https://www.cftc.gov/MarketReports/BankParticipationReports/ExplanatoryNotes/index.htm).

## 2. What can and cannot be known about banks and major traders

Public data does not reveal the complete proprietary order books, customer flow, internal risk, stop levels or live positions of global banks. OTC FX is fragmented and bilateral. No public dataset allows MGX to truthfully say "Bank X is buying EURUSD now" or "Trader Y has opened this position".

Permitted evidence:
- Aggregate CFTC TFF dealer/intermediary positioning as a delayed futures-market context series.
- CFTC Bank Participation Report: monthly aggregate positions for US and non-US bank groups in reportable futures markets. This is the closest public bank-positioning context in the source list, but it does not identify individual banks or reveal OTC spot dealing books.
- Public exchange futures/options volume, open interest, and order-book events where access and redistribution rights permit.
- Public regulatory filings, official enforcement releases, central-bank disclosures and documented fund letters.
- Public interviews and research, labelled as attributed statements rather than independently verified trading records.

Not permitted:
- Inferring a specific bank's current trade from candle shape, volume, COT category or a social-media post.
- Presenting COT dealer/intermediary category as named-bank positioning.
- Treating 13F as real-time, comprehensive or forex-specific holdings.
- Scraping, bypassing access controls, or using confidential/inside information.
- Copying a famous trader's alleged strategy without traceable primary evidence and out-of-sample validation.

## 3. Strategy-style research library

Maintain strategy profiles as research hypotheses with source citations and explicit failure modes. Initial taxonomy:
- Macro/discretionary: rates, policy divergence, inflation, growth and geopolitical risk.
- Trend/momentum / CTA: time-series momentum, breakout and volatility targeting.
- Carry/value: rate differentials, forward points and valuation anchors; explicit crash-risk control.
- Mean reversion: range/valuation dislocations; disabled during trend/regime breaks.
- Event-driven: scheduled data, central-bank decisions and unscheduled shocks; pre/post-event spread and slippage controls.
- Systematic multi-factor: transparent feature definitions, point-in-time data and multiple-testing correction.
- Liquidity/microstructure: order-book imbalance, depth, cancellation and execution quality; only with venue-grade event data.
- Portfolio/relative value: cross-asset and currency-factor exposure, correlation, concentration and hedge effectiveness.

Each profile must contain: hypothesis, instruments, time horizon, required data, entry/exit logic description, risk model, known failure regimes, costs, evidence citations, sample window, in-sample/out-of-sample results, turnover, drawdown, tail loss, and status (HYPOTHESIS, RESEARCHED, OOS_VALIDATED, REJECTED). Do not attribute a style to a named person unless a primary public source supports it.

### Publicly documented case-study profiles (research context only)

- Ed Seykota: his own published FAQ describes trend as timeframe-dependent and emphasizes system context, riding winners, cutting losers and managing risk. MGX may classify this as a systematic trend-following case study; it must not claim to know his current portfolio, exact live parameters or present trades. Source: https://www.seykota.com/tt/Aggregation/Seykota_FAQ-1.html
- Stanley Druckenmiller: a direct Morgan Stanley interview discusses preference for trending markets, use of volatility for entry timing, and the role of conviction and thesis. MGX may classify this as discretionary macro / trend-aware case study, not a reproducible signal or a statement of his current holdings. Source: https://www.morganstanley.com/insights/videos/hard-lessons/duquesne-stan-druckenmiller-iliana-bouzali

These examples are source-attributed research notes, not a leaderboard, performance verification or copy-trading instruction. Any model derived from them must be independently specified and tested on point-in-time data.

## 4. Suspicious activity surveillance

mgx/authoritative_source_catalog.py registers primary regulator/standards metadata as REGISTERED_UNVERIFIED; it does not fetch or connect a feed. mgx/market_surveillance.py provides deterministic, explainable primitives:
- High cancel-to-new/execution ratio, only when complete order lifecycle is declared.
- Rapid multi-level cancellations without execution, a possible layering review indicator.
- Complete-book scans require per-venue sequence scope and sequence numbers on every event; missing, duplicate, gapped or timestamp-conflicting sequences downgrade the result to DATA_INSUFFICIENT.
- Cancel ratios count only cancellations after the matching new-order event; rapid multi-level alerts require distinct price levels cancelled within the configured rapid window.
- Cancel ratios, order lifecycles and event-burst windows are isolated by venue so IDs or activity from unrelated venues are never pooled.
- Same-beneficial-owner execution, only when trusted ownership linkage is supplied.
- Off-market execution price against an independent reference midpoint.
- Abnormal event burst, requiring venue sequencing and duplicate-feed controls.
- Robust price/volume outlier detection, which does not attribute an actor.
- Aggregated COT/TFF positioning comparison.
- Monthly CFTC Bank Participation Report comparison for US-bank and non-US-bank aggregates.

Every alert has REVIEW_REQUIRED, evidence event IDs, explanation and data requirements. It never labels a person or firm guilty, never creates a trade signal, and always returns NO_TRADE / execution_allowed=false.

### Detection limits

- Candle OHLC and broker tick volume can flag market anomalies only. They cannot establish spoofing, layering, wash trades, front-running or manipulation.
- Spoofing/layering requires full order lifecycle (new/amend/cancel/execute), venue sequence numbers, participant/beneficial-owner linkage where lawful, and market context.
- Wash-trade review requires reliable common-beneficial-owner linkage and venue trade reconstruction; shared IP/device/account labels alone are insufficient.
- Marking-the-close requires a defined benchmark/auction window, timestamped executions, positions and price-impact analysis.
- Front-running requires customer-order and proprietary-order chronology plus access/control evidence; public candles cannot detect it.
- Quote stuffing requires complete event capture and feed-duplication controls; a high event count alone is not misconduct.
- For OTC spot FX, a single broker's stream is not a consolidated interbank tape.

## 5. Alert triage and human governance

1. Preserve raw authorized evidence and source hashes; do not overwrite or normalize away original timestamps.
2. Check clock synchronization, symbol mapping, venue sequence gaps, duplicate events, market session and scheduled news.
3. Compare at least one independent reference source where rights permit.
4. Reconstruct the full order/trade lifecycle and distinguish cancelled, amended, rejected and executed quantities.
5. Calculate exposure, benchmark impact, spread, liquidity and plausible benign explanations.
6. Assign an independent reviewer; record dissent and missing evidence.
7. Escalate only through the user's lawful broker/compliance channel. MGX is not a regulator or a substitute for a firm's surveillance/AML obligations.
8. Keep alerts separate from strategy signals. A suspicious-activity alert must never trigger a trade.

### CFTC TFF import implementation (2026-12-08)

- `mgx/cftc_tff_import.py` parses the official CFTC TFF futures-only CSV export (dataset `gpe5-46if`) without network access or credentials.
- It maps all five published aggregate groups: Dealer/Intermediary, Asset Manager, Leveraged Funds, Other Reportables and Nonreportables.
- It validates required headers, dates, integer counts, open-interest bounds, duplicate/conflicting rows and file size/row limits; it preserves the SHA-256 of the exact imported bytes.
- Imports are explicitly `UNVERIFIED_IMPORT`; the hash proves byte identity only, not that the file really came from CFTC. An operator must verify the download source and publication context before any separate source-review workflow.
- Weekly position date is not a live timestamp. No forward-fill, named-bank inference, live polling, or trade signal is created. Output remains `NO_TRADE` / `execution_allowed=false`.
- This importer is a validated offline intake primitive; it is not yet persisted in the GFIMAC evidence store or connected to MIEDS. Until that separate integration is implemented and independently reviewed, the surveillance gate remains WAIT.

## 6. Integration gates

- P0: approved official-source registry entries, data-rights review, event schema, source/time lineage, stale/conflict handling.
- P0: order/trade-level data availability assessment per venue; if unavailable, display NOT_OBSERVABLE, not CLEAR.
- P0: MIEDS requires an explicit surveillance_state_by_opportunity mapping. Missing mapping, missing opportunity status, alerts, insufficient data, or NOT_OBSERVABLE states are WAIT; only RESEARCH_CONTINUE_NO_PATTERN_FLAGGED proceeds to the remaining human-review gates. Store-backed discovery currently injects an empty mapping and rejects caller-supplied clearance because validated venue-event ingestion is not yet integrated. This intentionally blocks store-backed candidates until a trusted surveillance evidence path is implemented. Independent Risk/Compliance veto remains final.
- P1: CFTC TFF and Bank Participation Report ingestion only after official dataset schemas, publication schedules, revisions and source rights are verified; preserve weekly/monthly as-of semantics.
- P1: strategy-style profiles with source provenance and walk-forward/OOS validation.
- P1: event reconstruction, case management, reviewer attribution and immutable audit trail.
- P2: multi-venue cross-market surveillance and licensed depth/order data only if separately approved.
- No live broker order, paid feed, hosting, credential, or irreversible external action is authorized by this design.

## 7. Acceptance criteria

- No claim of named-bank/individual live positioning without a direct, lawful, attributable source.
- Every displayed positioning number identifies futures/options market, category, report date, observation date, unit and publication lag.
- Every suspicious alert has raw evidence IDs, rule version, data completeness, independent reference and review status.
- MIEDS production caller supplies a point-in-time surveillance state for each opportunity; missing state is WAIT.
- Incomplete order-book coverage must yield NOT_OBSERVABLE or DATA_INSUFFICIENT.
- False-positive tests cover news spikes, roll/expiry, venue outages, duplicate feeds, crossed/stale quotes and legitimate liquidity provision.
- Backtests use point-in-time source versions and avoid lookahead.
- No alert, COT change or public trader-style profile grants execution permission.


## 8. Official source URLs

- BIS FX Global Code: https://www.bis.org/committees/mc/fx-global-code
- New York Fed FX Global Code resources: https://www.newyorkfed.org/fxc/fx-global-code
- CFTC COT landing page, methodology and release information: https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm
- CFTC TFF futures-only dataset: https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if
- CFTC public reporting environment / COT dataset directory: https://publicreporting.cftc.gov/stories/s/r4w3-av2u
- CFTC Market Data & Analysis (includes Bank Participation report schedule): https://www.cftc.gov/MarketReports/index.htm
- CFTC Market Surveillance Program: https://www.cftc.gov/IndustryOversight/MarketSurveillance/CFTCMarketSurveillanceProgram/index.htm
- ESMA Market Integrity / MAR: https://www.esma.europa.eu/esmas-activities/markets-and-infrastructure/market-integrity
- IOSCO Principles for the Regulation and Supervision of Commodity Derivatives Markets: https://www.iosco.org/library/pubdocs/pdf/IOSCOPD689.pdf
- SEC EDGAR: https://www.sec.gov/edgar/search/


## 7. Fail-closed integration audit (2026-12-08)

The initial surveillance feature exposed a mapping but allowed callers to omit it, which could bypass the surveillance branch. The follow-up hardening changes that behavior:

- Direct MIEDS scans return WAIT when the surveillance mapping is absent or the opportunity has no status.
- Store-managed discovery injects an empty surveillance mapping and does not accept caller-supplied clearance strings.
- Unit tests may supply an explicit no-pattern state only as deterministic fixture data.
- Until a trusted, provenance-checked order/trade event intake and report verifier are connected to the store, store-backed discovery remains WAIT. This is intentional fail-closed behavior, not a live surveillance claim.
- No trade execution authority is added; NO_TRADE and execution_allowed=false remain mandatory.

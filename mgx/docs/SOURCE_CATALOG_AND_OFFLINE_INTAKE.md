# MGX Source Mapping & Offline Intake Register

**Baseline:** `main` at `328689e34e9f08a0a7cd5634d835623264a082a0` (2026-12-09)  
**Purpose:** map public research references to the existing 12-department / 20-GFIMAC / 15-MIEDS contracts. Documentation only.  
**Status rule:** every URL in this document is a reference candidate, not a connection. Unless separately reviewed through the existing source-governance process, status remains `REGISTERED_UNVERIFIED`. No source-health success is implied.

## 1. Non-negotiable intake rules

1. Canonical OHLC is only the closed-bar export from the same MT5 broker/server being evaluated. The exporter is `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`; the only canonical parser is `mgx/mt5_ohlc_ingest.py`.
2. TradingView, Dukascopy, HistData, Yahoo, Investing and third-party GitHub datasets are comparison/research references only. Never import them as canonical broker candles or broker-execution evidence.
3. No live feed, network adapter, paid API, scraping, browser automation, scheduler, polling service or external account-data transmission is introduced here.
4. No Forex Factory scraping, anti-bot bypass, access-control circumvention or automated page extraction.
5. Official publisher/regulator first; then central bank/exchange; then research and secondary commentary. Two redistributors of the same upstream feed count as one evidence lineage.
6. News, sentiment, COT, positioning, candle patterns and technical studies are context/research evidence only. They are not buy/sell signals. All relevant outputs retain `NO_TRADE` and `execution_allowed=false`.
7. Keep all source records `REGISTERED_UNVERIFIED` until a separate human review records the exact dataset, rights, coverage, publication/observation time, methodology and evidence lineage. A URL or a passing test does not mean REVIEWED or CONNECTED.

## 2. Existing intake contracts — authoritative

### 2.1 Closed MT5 OHLC

Owner: `mgx/mt5_ohlc_ingest.py`; exporter: `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`.

Exact CSV header v2 (see `docs/MGX_MT5_CLOSED_OHLC_EXPORT_STAGE3.md`):

```csv
schema_version,source,broker_server_id,terminal_instance_id,symbol,timeframe,bar_open_utc,server_utc_offset_seconds,offset_evidence_ref,offset_verified_at_utc,offset_valid_from_utc,offset_valid_until_utc,open,high,low,close,tick_volume,volume_kind,bar_closed,captured_at_utc
```

- Required values: schema `2`; source `MT5_TERMINAL`; operator-supplied broker-server and terminal-instance labels; offset evidence reference, verification time and UTC validity interval; `bar_closed=true`; `volume_kind=BROKER_TICK`; timestamps UTC; timeframes M5, M15, M30, H1, H4, D1, W1.
- Identity labels are operator assertions, not cryptographic proof. Parser groups by broker, terminal, symbol and timeframe; downstream multi-timeframe context preserves the same identity scope.
- The old 14-column v1 schema is rejected with `ohlc_schema_v1_legacy_unverified_quarantined`; identity is never inferred and legacy data is not silently relabelled.
- The server offset must be evidenced for its exact UTC validity interval. A single exporter instance uses one fixed offset; reconfigure and export separate files for DST/offset changes.
- A header-only CSV is a template, not an importable dataset. Tick volume is broker tick activity, not consolidated spot-FX volume or exchange traded volume.
- Research outputs label identity `OPERATOR_ASSERTED_UNVERIFIED`, retain `NO_TRADE` and `execution_allowed=false`.

### 2.2 Economic calendar

Owner: `mgx/economic_calendar.py`; detailed contract: `docs/MGX_ECONOMIC_CALENDAR_EVENT_INTELLIGENCE.md`.

Required CSV header:

```csv
event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc
```

Optional columns: `previous,forecast,actual,unit,revision`.

- `source_url` must be HTTPS; country is ISO-3166 alpha-2 or GLOBAL; currency is semicolon-separated; timestamps are timezone-aware ISO-8601 and normalized to UTC.
- Status: SCHEDULED, RELEASED, CANCELLED, RESCHEDULED. Actual is allowed only for RELEASED; RESCHEDULED requires revision.
- The importer rejects a header-only file because it contains no events. The header above is a blank template, not test or market data.
- Import state remains `UNVERIFIED_IMPORT`; the CSV hash proves byte identity, not publisher authenticity.
- MQL5's calendar reference states its calendar timestamps use trade-server time, not UTC. If an operator transcribes an MQL5 calendar item, convert using the documented server offset and preserve the original source/time-zone context before entering UTC.

### 2.3 News article

Owner: `modules/news_ai/news_schema.py`. Existing article contract:
- `id`, `source`, `url`, timezone-aware `published_at`, `category`, `impact`, `sentiment`, `currencies`.
- Localized `title`, `summary`, `analysis`; Persian (`fa`) or English (`en`) must be present. Supported locales are fa/en/ar/tr.
- Existing validator currently accepts HTTP or HTTPS URLs. For new source references prefer HTTPS; do not silently change the code contract in this documentation-only PR.
- This is a manually supplied/editor-reviewed article object, not a news CSV importer. Preserve publisher wording and distinguish fact, attributed claim and analyst interpretation. No auto-translation of financial claims.

### 2.4 CFTC positioning

- Weekly TFF: `mgx/cftc_tff_import.py`; official dataset `gpe5-46if`; accepts the operator-downloaded official CFTC Futures-Only CSV. It does not fetch or authenticate the file.
- Monthly BPR: `mgx/cftc_bpr_import.py`; accepts operator-copied pipe-delimited table text from the official CFTC report; the public report is HTML and this parser does not scrape it.
- Both outputs remain `UNVERIFIED_IMPORT`, `NO_TRADE`, `execution_allowed=false`. TFF is delayed futures positioning; BPR is monthly aggregate US/non-US bank group positioning, not named-bank positions or OTC spot books.
- The source catalogue already contains CFTC TFF/BPR-related official metadata, still `REGISTERED_UNVERIFIED`. Do not promote it based on successful parsing.

## 3. Department mapping (12)

| Department | Source priority / preferred site | GitHub reference where useful | Existing project intake / evidence | Mode and boundary |
|---|---|---|---|---|
| D01 Market Structure & Price Action | Same-broker MT5 closed OHLC first; TradingView chart and Dukascopy/HistData only for visual/history cross-check | `TA-Lib/ta-lib-python`, `matplotlib/mplfinance`, `tradingview/lightweight-charts`, `joshyattridge/smart-money-concepts` | `mgx/mt5_ohlc_ingest.py` → `mgx/market_structure.py` / `mgx/chart_geometry.py`; exact MT5 OHLC CSV only | MT5 CSV import allowed. External charts/history view-only; SMC repo is code/research reference, not an authority or signal |
| D02 Quantitative Research & Statistics | Primary datasets from official publishers (BIS, central banks, CFTC, exchanges); use frozen local datasets | TA-Lib for feature calculations; mplfinance for visual diagnostics | Existing frozen dataset, feature and validation contracts in `mgx/phase2_services.py`, `mgx/execution_lab.py` | Manually staged data only where an existing parser/contract exists; no API-client repo becomes a data source |
| D03 Market Data & Quality | Broker's own MT5 terminal for canonical candles; official publisher for each non-price dataset | No provider repository required | `mgx/mt5_ohlc_ingest.py`, `mgx/market_data_ingest.py`, `mgx/data_quality.py`, GFIMAC source/evidence envelope | MT5 OHLC CSV and already-supported manual CFTC/calendar imports; all other sources require separate contract review |
| D04 Liquidity & Execution Research | Actual broker MT5 quote/fill records and broker statements; CME/venue data only for that named exchange instrument | No GitHub provider recommended | Existing MT5 local quote/fill evidence, `mgx/execution_lab.py`, `mgx/brokers.py` | Local evidence only; no external site can prove this broker's spread, fill, slippage or rejection |
| D05 Macro & Fundamental Research | Federal Reserve, FRED, ECB, BIS; Fed H.10 for published FX rates | `mortada/fredapi` is an API client only; not used here | Manually transcribed/downloaded official publication references in existing GFIMAC evidence envelopes; calendar via `mgx/economic_calendar.py` | Site viewing/manual evidence; no FRED API client or automatic retrieval added |
| D06 Technical Pattern Research | Same-broker closed MT5 OHLC; external charting only as independent visual context | TA-Lib, mplfinance, Lightweight Charts, smart-money-concepts | Existing indicator/pattern/geometry modules; same MT5 OHLC CSV | MT5 CSV import allowed; code repositories are calculation/visualization references, not proof of edge |
| D07 World Intelligence & News | Original central-bank, government/statistics office, regulator and exchange releases first; GDELT only as discovery/coverage context | `ProsusAI/finBERT` for offline NLP research; `alex9smith/gdelt-doc-api` is an API client and is not run | Manual article object under `modules/news_ai/news_schema.py`; calendar CSV under `mgx/economic_calendar.py` | Manual editorial entry only. GDELT, FinBERT and secondary calendars are not verified news publishers and cannot issue trade signals |
| D08 Crypto & Digital Asset Research | Official protocol documentation, chain explorers and venue/regulator primary disclosures | No repository from the supplied list is an authoritative token registry | Existing canonical asset/venue evidence contracts; no source-specific CSV intake in this scope | Manual evidence dossier only; ticker-only or social claims are insufficient |
| D09 Broker Due Diligence | Exact legal entity in FCA Financial Services Register, NFA BASIC and the relevant home regulator; official broker legal/rule pages | No GitHub repository recommended | `mgx/brokers.py`, `modules/broker_directory`; record entity ID, regulator, evidence date, source URL and exact permissions | Manual evidence entry only. FCA/NFA searches are public register observations, not broker endorsement; verify clone warnings and entity/brand mismatch |
| D10 Portfolio & Capital Risk | Same-broker MT5 account-local statements for the user's own account; official rates for valuation context | No external portfolio feed repo | Existing account/risk services and local account evidence | Do not upload account identifiers, balances or statements to third parties or GitHub; local-only |
| D11 Strategy Validation & Research Lab | Closed MT5 broker history for broker-specific replay; external history only as separately labelled robustness comparison | TA-Lib and mplfinance as offline research libraries; FX-1-Minute-Data / dukascopy-node as noncanonical history references | Existing frozen dataset, cost model, walk-forward and holdout contracts | Only canonical MT5 export is eligible for broker-specific validation; other history cannot establish fills or broker execution |
| D12 Security, Governance & Independent Audit | Official regulator publications, publisher terms/licences, GitHub repository audit trail | No third-party collector repository | Existing governance control plane, append-only evidence and approval controls | Manual source review and audit only; no credentials, account data, scraping, automation or permission expansion |

## 4. GFIMAC mapping (20 domains)

| GFIMAC domain | Preferred primary reference(s) | Existing owner / evidence route | Availability classification |
|---|---|---|---|
| NEWS | Official publisher / central bank / regulator releases; GDELT only as a discovery index | `modules/news_ai/news_schema.py` manual article object | Manual article entry; GDELT API repo not used |
| PRICE & STRUCTURE | MT5 same-broker closed bars; TradingView/Dukascopy/HistData for comparison only | `mgx/mt5_ohlc_ingest.py`, `mgx/market_structure.py`, `mgx/chart_geometry.py` | MT5 CSV import only |
| CURRENCY STRENGTH | ECB reference rates and BIS effective exchange-rate series for slow macro context; pair basket must be built from complete same-time MT5 returns for intraday relative strength | Existing `calculate_currency_strength` in `mgx/mieds.py` | No direct standardized live source; manual source-backed series only; coverage gaps remain explicit |
| LIQUIDITY | Same-broker price structure for swing/zone hypotheses; CME order book only for its own listed contracts | `mgx/market_structure.py`, `mgx/chart_geometry.py` | MT5-derived structural evidence; no global OTC stop/order-book feed |
| VOLUME | New York Fed FX Committee semiannual volume survey for reported North American OTC activity (aggregate context only); CME official futures volume/OI for CME contracts; broker tick-volume for that broker's FX chart | `mgx/market_data_ingest.py` with explicit `volume_kind` | MT5 tick-volume import; exchange volume only if future instrument-specific contract exists |
| CROSS-MARKET | Official exchange/central bank series (CME, BIS, ECB, Fed) with explicit instrument and timestamps | Existing MIEDS quote/evidence contracts | No supplied unified cross-market CSV adapter; manual records only |
| SESSIONS | IANA Time Zone Database (https://www.iana.org/time-zones) for DST rules; named financial-centre time zones; official exchange holiday calendars where applicable | `mgx/session_calendar.py` | Manually defined IANA session calendar; not a live session feed. Existing DST/holiday limitations remain |
| BROKER | FCA Register, NFA BASIC and home regulator registers; official broker legal disclosures | `mgx/brokers.py`, `modules/broker_directory` | Manual evidence dossier; no broker ranking based on marketing pages |
| VOLATILITY | Same-broker MT5 closed OHLC; official exchange volatility/derivative references where applicable | `mgx/analysis_units.py`, existing technical research | MT5 OHLC-derived calculation; external VIX etc. only for its own underlying |
| CORRELATION | Same-time canonical MT5 pair returns; official cross-asset series with market-kind/contract mapping | Portfolio risk services and MIEDS | Derived locally from manually imported valid series; no fill-forward of missing pairs |
| POSITIONING / COT | CFTC TFF Futures-Only weekly and CFTC BPR monthly | `mgx/cftc_tff_import.py`, `mgx/cftc_bpr_import.py`, `mgx/authoritative_source_catalog.py` | Operator CSV import (TFF) and operator pipe-text import (BPR); delayed, aggregate, UNVERIFIED_IMPORT |
| OPTIONS | CME FX futures/options volume/OI; Cboe only for instruments actually listed there; BIS OTC options aggregates for market-level context | No dedicated options intake module in current contract set | View-only references; no option-chain CSV importer / no conflation of listed and OTC options |
| GEOPOLITICAL | Government, central-bank, regulator and official multilateral releases | Manual event/news evidence under existing news schema | Manual editorial entry; GDELT is discovery-only, not verification |
| SENTIMENT | Myfxbook Community Outlook as a self-selected platform-user sample only; CFTC COT is positioning, not sentiment | No dedicated sentiment source contract | View-only; no provider-backed representative sentiment intake |
| SEASONALITY | Historical MT5 closed-bar samples; official calendar for holiday/session effects | Existing quant/research validation | MT5 CSV-derived research only; no validated edge implied |
| QUANT | Official-source datasets and frozen MT5 samples | `mgx/phase2_services.py`, `mgx/execution_lab.py` | Manual datasets under existing evidence contract; no new engine |
| PROP | FTMO official rules and the exact named prop firm's current rule page | `modules/ftmo_compliance`, `mgx/account_survival.py` | Manual rule capture with effective date/version; never use affiliate summaries |
| PORTFOLIO | User-local MT5 account records and official reference rates | `mgx/account_survival.py`, `mgx/phase2_services.py` | Local-only account evidence; do not transmit account data |
| EXECUTION | Same broker's MT5 quote, order and fill history; official venue stats for exchange products | `mgx/execution_lab.py`, `mgx/brokers.py` | Local broker evidence only; no third-party chart can verify execution |
| SECURITY | Official regulator/security advisories, publisher terms and repository audit evidence | Governance control plane / Phase 3 journal | Manual evidence only; never store secrets |

## 5. MIEDS collector mapping (15 domains)

| MIEDS collector | Preferred source | Existing intake | Manual entry capability |
|---|---|---|---|
| price | MT5 same-broker terminal | Existing local MT5 quote CSV / Phase 3 quote bridge | Yes, existing local quote path; not a web feed |
| OHLC | MT5 closed-bar exporter only | `mgx/mt5_ohlc_ingest.py` exact CSV | Yes, canonical CSV |
| ticks | MT5 terminal observations; do not describe timer samples as complete tick tape | Existing quote collector is sampled, not full tick tape | Limited local quote evidence; no tick-tape importer asserted |
| spread | Same broker MT5 bid/ask snapshots | Existing local MT5 quote ingest | Local evidence; no external site substitution |
| volume | MT5 broker tick-volume; New York Fed FX Committee survey for historical North American OTC aggregate context; CME exchange volume only for CME contracts | OHLC parser accepts only `BROKER_TICK`; quote contract preserves market semantics | Yes for broker tick-volume inside OHLC CSV; no global spot volume |
| sessions | IANA time-zone rules plus explicitly versioned session definitions and official exchange holidays | `mgx/session_calendar.py` | Yes, operator-supplied calendar definitions; no automated calendar feed |
| economic calendar | MQL5 calendar viewed in terminal; official central-bank/statistical release calendars first | `mgx/economic_calendar.py` | Yes, existing calendar CSV |
| central banks | Fed, ECB, BoE, BoJ, SNB, BoC, RBA, RBNZ, PBoC official sites | Existing GFIMAC source/evidence envelope | Manual evidence only; no bank API integration |
| fundamentals | Official statistical agencies, central banks, BIS, FRED as a US macro distribution portal | Existing GFIMAC evidence records | Manual source-backed evidence only |
| currency strength | ECB/BIS daily reference/effective-rate data; same-horizon MT5 cross-pair returns for local measure | Existing MIEDS `calculate_currency_strength` | Manual source-backed input; incomplete universe must be flagged |
| correlation | Same timestamped canonical MT5 series or official exchange/central-bank series | Existing MIEDS/portfolio-risk contracts | Derived locally from eligible manual datasets |
| volatility | Same-broker closed MT5 OHLC | Existing analysis units / technical modules | Derived locally from canonical CSV |
| broker feed | Same broker's MT5 terminal and local quote export | Existing MT5 local quote ingest | Local only; no external broker feed connected |
| historical data | MT5 same-broker history for canonical replay; Dukascopy/HistData/FX-1-Minute-Data only as labelled external research | Canonical MT5 OHLC importer rejects non-MT5 source values | External history is view/research only; not canonical import |
| news | Original publisher and official institutional releases; secondary news sites only as leads | Existing news article schema | Manual article entry; no news CSV importer or scraping |

## 6. Source-by-source disposition of the supplied list

### Price, charts and technical repositories
- TradingView chart, Investing.com Forex charts: **view-only**. Useful for independent visual context; not canonical broker candles.
- Dukascopy historical data, HistData: **view/research-only**. Different venue/provider history; not broker execution evidence and not accepted by the MT5 OHLC parser.
- `philipperemy/FX-1-Minute-Data`: **research-only** third-party historical files; verify provenance, rights, symbol/timezone conventions and gaps before any offline comparison. Not canonical.
- `Leo4815162342/dukascopy-node`: **not adopted**. It is a Node/CLI downloader and can retrieve historical and real-time rates; using it would introduce network retrieval outside this scope. Never use its output as the MT5 broker candle stream.
- `TA-Lib/ta-lib-python`: **offline calculation library reference** only; indicators/patterns do not validate data provenance or profitability.
- `matplotlib/mplfinance`, `tradingview/lightweight-charts`: **visualization libraries** only.
- `joshyattridge/smart-money-concepts`: **research-code reference** only; no strategy, pattern or OB/FVG claim is accepted without the existing point-in-time tests and independent validation.

### News and calendar
- Forex Factory, Investing.com, FXStreet, TradingView calendars: **manual visual reference only**. No scraping, polling, browser automation or access-control bypass. Prefer original issuer's release page for the event facts.
- MQL5 Economic Calendar: **manual visual reference**. MQL5 docs specify trade-server time; operator must normalize to UTC. No terminal calendar API integration is introduced.
- `ForexTradingTools/fxtt-mt5-news-calendar`: **not adopted**; third-party EA/calendar helper is not a primary publisher and is not part of current offline intake.
- GDELT project: **discovery/coverage research only**, not a verified primary publisher.
- `alex9smith/gdelt-doc-api`: **not adopted**; it is a network API client.
- `ProsusAI/finBERT`: **offline NLP model reference only**. It can classify text sentiment but cannot establish factual accuracy, source independence or trade direction.

### Macro, central banks and exchange rates
- Federal Reserve, Fed H.10, ECB and BIS: **preferred primary/official references**. Use dated releases and retain series/dataset ID, observation date, publication date, units and revision. Fed H.10 is a published reference-rate series, not intraday executable broker quotes.
- FRED: **official Federal Reserve Bank of St. Louis data portal** for distributed US macro series; treat the originating agency as the primary publisher when available.
- `mortada/fredapi`: **not adopted**; API client, not data source, and would add programmatic retrieval.
- BIS effective exchange rates are broad trade-weighted indices and are not intraday pair strength or a broker quote.

### Positioning, related markets, sentiment, brokers and prop
- CFTC COT TFF: **manual CSV import supported**; weekly futures categories, not spot FX or named-bank positions.
- CFTC BPR: **manual pipe-delimited text import supported**; monthly US/non-US bank-group aggregates only.
- `NDelventhal/cot_reports`: **not adopted**; helper/library is not CFTC and must not replace the official export or parser.
- CME FX daily volume/OI: **view/manual research** for listed CME futures/options only; not OTC spot FX volume.
- Cboe: **view-only reference** unless a precise currency option dataset, contract and rights are independently reviewed. Do not assume it supplies a complete global FX option chain.
- Kitco gold chart: **view-only secondary market context**; not a broker gold CFD feed or fill record.
- Yahoo Finance: **view-only secondary reference**; not authoritative FX spot or broker history.
- `ranaroussi/yfinance`: **not adopted**; network data client.
- Myfxbook Community Outlook: **view-only, self-selected user-account sample**; not representative global sentiment or institutional flow.
- FCA Financial Services Register and NFA BASIC: **official manual regulator-register checks**. Search the exact legal entity, permissions, status, warnings, clone firms and dates. A brand name match is not enough.
- FTMO: **official manual prop-rule reference** for FTMO only; capture effective date and version. Do not generalize its rules to other firms.

## 7. Known source gaps — do not mark as connected

1. **Currency strength:** there is a local calculation primitive, but no complete verified multi-pair feed or universal standard index for intraday FX. ECB/BIS series are slower macro context; local intraday measure requires complete same-horizon MT5 broker pairs and explicit coverage.
2. **Sessions:** a DST-aware local calendar exists, but definitions and holidays still require explicit versioned operator input. IANA supplies timezone rules, not an authoritative global FX session timetable.
3. **Spot FX volume:** no consolidated centralized spot-FX tape exists. The New York Fed FX Committee publishes periodic North American survey aggregates, not a global intraday tape; BIS publishes periodic global turnover surveys. MT5 `BROKER_TICK` is broker-specific tick activity; CME volume is exchange futures/options. Never combine or relabel them.
4. **Options:** official exchange products can describe their own listed currency derivatives; no complete OTC FX option surface/chain is currently available through the existing project intake contract.
5. **Sentiment:** Myfxbook is a bounded community sample; FinBERT is a text classifier, not a sentiment feed. No representative, reviewed sentiment provider is contracted.

## 8. Source status and decision rules

- This document does not register any new `SourceContract` objects and does not change `mgx/authoritative_source_catalog.py`.
- New candidates remain `REGISTERED_UNVERIFIED`; manually imported rows remain `UNVERIFIED_IMPORT` until provenance review.
- Do not set `REVIEWED` or `CONNECTED` based on a URL, a web page view, a GitHub repository, parser success or CI success.
- A later review must record the exact legal publisher, dataset, licence/rights, observation and publication timestamps, update/revision policy, coverage, market kind, units, timezone, independence lineage, local import evidence and failure limitations.
- No account identifiers, login, balances, equity, margin, positions, order history, secrets or credentials are to be sent to a provider or committed to GitHub.
- Research outputs from all these sources remain `NO_TRADE` and `execution_allowed=false`.

## 9. Related source references

- MQL5 Economic Calendar time semantics: https://www.mql5.com/en/docs/calendar
- BIS 2025 OTC FX turnover and market fragmentation: https://www.bis.org/statistics/rpfx25_fx.pdf
- BIS Data Portal / effective exchange rates and terms: https://data.bis.org/
- New York Fed FX Volume Survey: https://www.newyorkfed.org/fxc/fx-volume-survey
- IANA Time Zone Database: https://www.iana.org/time-zones
- CME FX Daily Volume and Open Interest: https://www.cmegroup.com/market-data/browse-data/fx-volume.html
- FCA Financial Services Register: https://www.fca.org.uk/firms/financial-services-register
- NFA BASIC: https://www.nfa.futures.org/basicnet/
- FTMO rules: https://ftmo.com/en/


## 10. Legacy example-file warning

- Root `news_calendar.example.csv` now contains the blank 11-column header required by `mgx/economic_calendar.py`; it is a template, not an event dataset.
- `apps/control_center/data/economic_calendar.example.csv` contains an illustrative row with an `example.invalid` URL; it is UI/schema illustration only, not a real event or an acceptable source record.
- The canonical calendar contract remains the required 11-column header in section 2.2. No live event or verified source record is supplied by either example file.


## 11. Field-level crosswalk for every structural area

The following are the existing department input/output contracts from `mgx/departments.py`, followed by GFIMAC's exact `required_evidence` keys from `mgx/gfimac.py`. They are field requirements, not claims that a provider or importer exists.

### 11.1 Department input/output fields

| Department | Data type / required input keys | Existing output keys | Existing route / intake mode |
|---|---|---|---|
| D01 | OHLC with point-in-time bar timestamps; `instrument_metadata` | `structure_report`, `zone_candidates` | MT5 closed-bar CSV only; external charts view-only |
| D02 | `versioned_features`, `frozen_datasets` | `statistical_report`, `sensitivity_report` | Existing research/validation datasets; no new API |
| D03 | `provider_dataset`, `venue_calendar`, source/time/quality provenance | `validated_data_envelope`, `quality_quarantine` | Existing parsers and GFIMAC; only explicit supported CSV imports |
| D04 | `timestamped_quotes_and_fills`, `fee_schedule` | `execution_cost_report`, `stratified_comparison` | Local same-broker quote/fill evidence; no public chart substitute |
| D05 | `dated_primary_sources`, `macro_series` | `macro_scenarios`, `event_risk_map` | Manually referenced official releases/series |
| D06 | `validated_ohlcv`, `declared_parameters` | `pattern_candidates`, `indicator_report` | MT5 OHLC CSV; calculation libraries offline only |
| D07 | `licensed_sources`, `official_calendars` | `verified_event_briefs`, `uncertainty_labels` | Manual news article and calendar CSV contracts |
| D08 | `canonical_asset_registry`, `protocol_sources`, `venue_data` | `asset_dossier`, `protocol_risk_report` | Manually curated evidence; no ticker-only identity |
| D09 | `legal_entity_identity`, `regulator_evidence`, `fee_and_execution_evidence` | `broker_dossier`, `hard_stop_findings` | Manual official-register evidence; exact entity match required |
| D10 | `hypothetical_exposures`, `validated_market_data` | `risk_report`, `stress_scenarios`, `no_trade_flags` | Existing local portfolio/risk services; account data stays local |
| D11 | `frozen_dataset`, `versioned_strategy`, `cost_model` | `validation_report`, `reproducibility_manifest` | Existing replay/walk-forward/holdout contracts |
| D12 | `action_manifest`, `approval_evidence`, `audit_events` | `governance_findings`, `veto_or_clearance_record` | Existing governance/audit records; independent review only |

### 11.2 GFIMAC exact required-evidence keys

| GFIMAC area | Exact required evidence fields | Intake / limitation |
|---|---|---|
| NEWS | `publisher_id`, `published_at_utc`, `received_at_utc`, `verification_state` | Manual news object; no news CSV importer |
| PRICE | `instrument_id`, `venue_or_broker`, `event_time_utc`, `source_id` | MT5 OHLC/quote only for canonical broker evidence |
| CURRENCY | `pair_universe`, `base_quote_currency`, `as_of_utc` | Local calculation; incomplete pair coverage must remain visible |
| LIQUIDITY | `confirmed_pivots`, `timeframe`, `invalidation` | Structural hypotheses from closed bars; no OTC order book |
| VOLUME | `volume_type`, `venue_scope`, `source_id` | Broker tick vs exchange volume must never be conflated |
| CROSS_MARKET | `canonical_instrument_ids`, `synchronized_as_of_utc` | Manual mapped series; unlike contracts are not comparable |
| SESSIONS | `iana_timezone`, `calendar_date`, `session_definition_version`, `as_of_utc` | Operator-defined IANA calendar; DST/holiday ambiguity blocks |
| BROKER | `legal_entity_id`, `evidence_date`, `source_reference` | Official regulator evidence; exact legal entity |
| VOLATILITY | `instrument_id`, `window`, `method`, `as_of_utc` | Derived from eligible closed bars; no future observations |
| CORRELATION | `instrument_pair`, `window`, `sample_count`, `as_of_utc` | Same-time compatible series; insufficient samples remain uncertain |
| POSITIONING | `report_period`, `publication_time_utc`, `source_id` | CFTC TFF/BPR manual imports; never show as live |
| OPTIONS | `venue`, `expiry`, `contract_spec`, `source_id` | View-only until an instrument-specific reviewed intake exists |
| GEOPOLITICAL | `publisher_id`, `event_time_utc`, `verification_state` | Official source/manual verification; rumor is not fact |
| SENTIMENT | `population_scope`, `sample_time_utc`, `provider_id` | Myfxbook is sample-scoped view-only, not representative |
| SEASONALITY | `sample_period`, `sample_count`, `out_of_sample_status` | Historical research only; in-sample pattern is not an edge |
| QUANT | `dataset_hash`, `sample_count`, `cost_model`, `validation_protocol` | Frozen, reproducible datasets; no unsupported probability |
| PROP | `official_rule_reference`, `retrieved_at_utc`, `effective_from_utc`, `rule_version` | Manual official rule capture; stale/unknown rules block |
| PORTFOLIO | `account_id`, `base_currency`, `as_of_utc` | Local-only account evidence; do not export account data |
| EXECUTION | `broker_id`, `fill_or_quote_evidence`, `measurement_window` | Same-broker local evidence only |
| SECURITY | `actor_ref`, `event_time_utc`, `audit_ref` | Existing local audit chain; no secrets or untrusted actor claims |

### 11.3 MIEDS 15 collector data fields and intake

All MIEDS records additionally require source ID/version, rights basis, canonical instrument and market kind where relevant, event and receive timestamps in UTC, quality verdict, completeness, duplicate identity/payload hash and explicit data semantics. These generic requirements do not create an importer.

| MIEDS collector | Data-specific fields | Existing intake / mode |
|---|---|---|
| price | broker_server, symbol, bid, ask, source_time, received_utc, market_kind, contract_spec, rights_basis, quality | Existing local MT5 quote CSV and Phase 3 bridge |
| OHLC | Exact 20-column schema-v2 contract in section 2.1, including broker/terminal labels and offset-evidence validity; OHLC values, bar-open UTC, tick volume and closed flag | Canonical MT5 schema-v2 CSV import; legacy v1 quarantined |
| ticks | broker_server, symbol, source_time_msc, received_utc, bid/ask, flags, capture_mode | Existing sampled quote collector is not a full tick tape; no full-tick importer claimed |
| spread | bid, ask, source_time_utc, received_utc, broker_server, symbol, sample/measurement window | Derived locally from same-broker quotes |
| volume | volume_type, venue_scope, source_id, instrument/contract, event time, amount/unit | MT5 OHLC accepts BROKER_TICK only; no consolidated spot volume |
| sessions | IANA zone, local calendar date, session definition/version, local open/close, holiday, DST fold, as_of_utc | Operator-supplied local calendar |
| economic calendar | Exact required/optional fields in section 2.2 | Existing manual CSV importer |
| central banks | publisher/source ID, official URL, release ID, published_at_utc, effective date, statement/data series, observation period, value, unit, revision | Manual official-release evidence only |
| fundamentals | source/dataset ID, observation date, publication date, country/currency, value, unit, revision and methodology | Manual official series evidence only |
| currency strength | complete pair universe, pair IDs, base/quote, same-horizon returns, horizon, as_of_utc, coverage count | Existing MIEDS calculation; manual source-backed pairs |
| correlation | canonical instrument IDs, compatible market kinds/contracts, return window, sample_count, as_of_utc | Existing MIEDS/portfolio-risk calculation |
| volatility | canonical instrument, closed-bar series, window, method/version, price units, as_of_utc | Existing OHLC/analysis modules |
| broker feed | broker_server, symbol, bid, ask, source time, receive time, quote flags, market/contract mapping, rights basis | Existing local MT5 quote intake only |
| historical data | MT5 schema-v2 20-column contract for canonical data; external dataset ID/provider/timezone/licence for separately labelled research | Only MT5 schema-v2 CSV canonical; legacy v1 quarantined and third-party history is not imported as broker candles |
| news | Exact article fields and localized text contract in section 2.3 | Existing manual article object; no news CSV importer |



## 12. Direct source locator register (URL presence is not review or connection)

All entries below are **reference URLs only**. A URL/repository lookup does not verify licence to reuse underlying data, methodology, completeness, timeliness, independence, or fitness for a specific instrument. Keep all source records `REGISTERED_UNVERIFIED`. Repository metadata existence was checked against GitHub on 2026-12-09 for the repositories in this table; this is not a code, security, dependency, licence-compliance or output-quality audit.

### 12.1 Price, charting and technical code

| Reference | Direct URL | Intended use | Allowed mode |
|---|---|---|---|
| TradingView chart | https://www.tradingview.com/chart/ | Visual comparison | View only |
| Dukascopy historical data | https://www.dukascopy.com/swiss/english/fx-market-tools/historical-data/ | Separate historical research | View/download for separately labelled research only; never canonical MT5 candles |
| HistData | https://www.histdata.com/download-free-forex-historical-data/ | Separate historical research | View/download for separately labelled research only; never canonical MT5 candles |
| Investing.com Forex charts | https://www.investing.com/charts/forex-charts | Visual comparison | View only |
| FX-1-Minute-Data | https://github.com/philipperemy/FX-1-Minute-Data | Third-party historical files | Research-only; provenance, timezone, symbol mapping, rights and gaps unverified |
| dukascopy-node | https://github.com/Leo4815162342/dukascopy-node | Historical/real-time downloader code | Not adopted; network downloader outside this offline scope |
| TA-Lib Python | https://github.com/TA-Lib/ta-lib-python | Offline indicator/pattern calculations | Code reference only; not a data source or edge validation |
| mplfinance | https://github.com/matplotlib/mplfinance | Offline chart visualization | Code reference only |
| Lightweight Charts | https://github.com/tradingview/lightweight-charts | Chart UI visualization | Code reference only |
| smart-money-concepts | https://github.com/joshyattridge/smart-money-concepts | SMC/ICT research calculations | Code reference only; independent point-in-time validation required |

### 12.2 News and economic calendar

| Reference | Direct URL | Intended use | Allowed mode |
|---|---|---|---|
| Forex Factory calendar | https://www.forexfactory.com/calendar | Visual event cross-check | View only; no scraper, no bypass, no republishing |
| Investing.com calendar | https://www.investing.com/economic-calendar/ | Visual event cross-check | View only; no scraper |
| FXStreet calendar | https://www.fxstreet.com/economic-calendar | Visual event cross-check | View only; no API use or paid access |
| MQL5 calendar reference | https://www.mql5.com/en/economic-calendar/ | Platform calendar visual reference | View only; documented server-time semantics apply |
| TradingView economic calendar | https://www.tradingview.com/economic-calendar/ | Visual event cross-check | View only |
| fxtt MT5 news calendar | https://github.com/ForexTradingTools/fxtt-mt5-news-calendar | Third-party indicator code | Not adopted; existing MQL5 calendar/API integration is not authorized by this source map |
| GDELT project | https://www.gdeltproject.org/ | News/event discovery context | View/research only; discovery is not publisher verification |
| gdelt-doc-api | https://github.com/alex9smith/gdelt-doc-api | GDELT API client | Not adopted; programmatic network client |
| FinBERT | https://github.com/ProsusAI/finBERT | Offline text-classification research | Model/code reference only; not a factual verifier or directional signal |

### 12.3 Macro, central banks and reference rates

| Reference | Direct URL | Intended use | Allowed mode |
|---|---|---|---|
| Federal Reserve | https://www.federalreserve.gov/ | Official policy and statistical publications | View/manual evidence |
| FRED | https://fred.stlouisfed.org/ | Macro series distribution and discovery | View/manual download; originating agency remains primary where identifiable |
| ECB | https://www.ecb.europa.eu/ | Official central-bank publications and reference rates | View/manual evidence |
| Federal Reserve H.10 | https://www.federalreserve.gov/releases/h10/ | Published daily bilateral FX rates, released weekly | View/manual research; not executable intraday quotes |
| BIS Data Portal | https://data.bis.org/ | Effective exchange rates, turnover and global banking/statistical series | View/manual research; preserve observation period and methodology |
| fredapi | https://github.com/mortada/fredapi | FRED API client | Not adopted; would add programmatic retrieval |

### 12.4 Positioning, related markets, sentiment, broker and prop

| Reference | Direct URL | Intended use | Allowed mode |
|---|---|---|---|
| CFTC COT index | https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm | Official COT reports and explanations | View/manual evidence |
| CFTC TFF dataset | https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if | Weekly TFF Futures-Only data | Existing manual CSV importer |
| cot_reports | https://github.com/NDelventhal/cot_reports | Third-party COT downloader/parser | Not adopted; official CFTC export and existing importer take precedence |
| Kitco gold chart | https://www.kitco.com/charts/gold | Secondary gold-price context | View only; not broker CFD price/fill evidence |
| Yahoo Finance | https://finance.yahoo.com/ | Secondary cross-check | View only; not canonical FX broker history |
| yfinance | https://github.com/ranaroussi/yfinance | Yahoo Finance downloader | Not adopted; network client |
| Cboe | https://www.cboe.com/ | Listed products and market education | View only until exact instrument, contract, data scope and rights are reviewed |
| Myfxbook Community Outlook | https://www.myfxbook.com/community/outlook | Platform-user positioning/sentiment sample | View only; sample is self-selected and not market-wide |
| NFA BASIC | https://www.nfa.futures.org/basicnet/ | US regulator registration/background checks | Manual exact-entity verification |
| FCA Financial Services Register | https://www.fca.org.uk/firms/financial-services-register | UK regulator register and clone warnings | Manual exact-entity verification |
| FTMO | https://ftmo.com/en/ | FTMO official product/rule reference | Manual rule capture only; check current product/phase/version |

### 12.5 Fresh source-specific cautions

- New York Fed FX Committee's survey is semiannual and based on a one-month reporting period (April/October); its published coverage is North American and includes OTC spot, forwards, swaps and options. The latest page describes 20 participating reporting institutions for the April 2026 survey. It is a useful periodic aggregate, not a continuous global tape, order book or broker feed.
- CME's daily FX report describes its listed FX futures/options and OTC FX transaction reporting. Keep product categories and venue scope separate; do not label a mixed or aggregate report as consolidated spot FX volume.
- Fed H.10 publishes daily bilateral exchange rates and dollar indexes for the previous business week, with the regular release on Monday (or next business day after a holiday). It is not a live executable quote.
- Myfxbook Community Outlook displays the platform's user-account sample. Its visible percentages and lots must retain that population scope and must not be generalized to banks or the global market.
- FTMO rules can differ by product, evaluation phase, account type and order date. The exact current official rules and effective date must be captured per account; never assume one generic set of rules.
- CFTC TFF and BPR remain aggregate, delayed positioning reports, not named-bank positions, customer flow or real-time spot exposure.


### 12.6 Repository licence and reuse triage (checked 2026-12-09)

This is a preliminary repository-level check, not legal advice and not approval to copy, bundle, redistribute, or use any downloaded dataset. GitHub's repository `license.spdx_id` metadata and the repository's top-level licence file may describe code, not the licence of separately hosted market data, model weights, training corpora, dependencies, trademarks, or third-party assets. Recheck the exact pinned release/commit and all bundled components before any adoption.

| Repository | GitHub licence metadata / observed licence file | Triage for MGX |
|---|---|---|
| `philipperemy/FX-1-Minute-Data` | Apache-2.0 metadata | Code/repository licence does not establish rights or provenance for the historical data files. Dataset remains research-only; obtain dataset-specific rights and lineage before reuse. |
| `Leo4815162342/dukascopy-node` | Current `master` LICENSE is a Commercial Use Revenue Share License for v1.52.0+; commercial use requires 30% of attributable revenue, or a written agreement on revenue base where not measurable. The same file says prior MIT grants continue for v1.51.1 and earlier material. | **DO NOT ADOPT current versions** for this zero-cost/commercially sensitive project. Do not treat it as MIT. Older releases require exact version/provenance and notice review; no downloader is enabled. |
| `TA-Lib/ta-lib-python` | BSD-2-Clause metadata | Candidate code dependency only; verify exact release and native TA-Lib dependency/licences before bundling. |
| `matplotlib/mplfinance` | GitHub metadata: NOASSERTION; top-level LICENSE file contains a Matplotlib Development Team licence agreement. | **LEGAL REVIEW REQUIRED**. Do not infer a standard SPDX grant from repository metadata; inspect exact package release, notices and dependencies before distribution. |
| `tradingview/lightweight-charts` | Apache-2.0 metadata | Candidate visualization code only; verify exact release, NOTICE and attribution/trademark requirements before bundling. |
| `joshyattridge/smart-money-concepts` | MIT metadata | Candidate research code only; verify pinned commit and dependencies; no signal authority or validated edge implied. |
| `ForexTradingTools/fxtt-mt5-news-calendar` | MIT metadata | Not adopted. Code licence does not grant rights to underlying calendar/news content or authorize an MT5 integration/feed. |
| `alex9smith/gdelt-doc-api` | MIT metadata | Not adopted; API client code does not change the no-network/no-API restriction or make GDELT a verified publisher. |
| `mortada/fredapi` | Apache-2.0 metadata | Not adopted; API client only. FRED series retain originating-agency terms and attribution requirements. |
| `NDelventhal/cot_reports` | MIT metadata | Not adopted; parser/downloader licence does not replace CFTC source provenance or data-use review. |
| `ranaroussi/yfinance` | Apache-2.0 metadata | Not adopted; API/network client. Yahoo Finance terms and underlying exchange data rights are separate. |
| `ProsusAI/finBERT` | Apache-2.0 metadata | Candidate offline NLP research only. Separately verify model weights, training-data provenance, dependencies and inference limitations before bundling. |

**Disposition:** no third-party repository is adopted as a runtime dependency by this PR. No package is installed, vendored, copied or executed. Keep the existing source-state rule; licence metadata alone never promotes a source to `REVIEWED` or `CONNECTED`.

## 13. Contract and data-quality audit (static source review, 2026-12-09)

Scope: source-code and test review of the existing OHLC, calendar, news, TFF and BPR intake contracts. No live data, credentials, broker account data or external services were used. Findings below are code-level observations, not proof of a production incident. Existing parser tests cover many malformed-input cases, but a passing parser test does not establish source authenticity or operational freshness.

### 13.1 Findings and required disposition

| ID | Severity | Existing contract / observed behavior | Risk | Required next action |
|---|---|---|---|---|
| DQ-01 | **IMPLEMENTED IN PR #191; OPERATOR VERIFICATION PENDING** | Schema-v2 adds broker_server_id and terminal_instance_id, requires them as operator-supplied labels, partitions parser groups by broker/terminal/symbol/timeframe, quarantines legacy v1, and isolates unscoped legacy reports. | Labels are not cryptographically authenticated; an operator can still misidentify a terminal or broker. | Verify labels against the actual terminal/server during controlled operator intake; retain `OPERATOR_ASSERTED_UNVERIFIED` until independently reviewed. Do not treat schema presence as broker authentication. |
| DQ-02 | **IMPLEMENTED IN PR #191; HISTORICAL/DST EVIDENCE STILL OPERATOR-DEPENDENT** | Schema-v2 requires an offset-evidence reference, verification timestamp and UTC validity bounds; importer checks each bar against its declared interval. Exporter uses one configured offset per run/file. | Incorrect operator evidence or an offset carried across a DST transition can still shift timestamps; MT5 runtime and terminal-time reconciliation are not verified. | Require human review of offset evidence and validity intervals; create a separately evidenced export/configuration for each offset regime. Validate DST boundaries against the broker terminal before relying on history. |
| DQ-03 | **PARTIALLY IMPLEMENTED IN PR #191; COVERAGE POLICY PENDING** | Schema-v2 quality audit detects adjacent-interval gap candidates, stale last bars, future bars relative to report as-of time, conflicting duplicates and invalid input; it does not synthesize missing bars. | Without operator-declared expected coverage and session/holiday calendars, an interval candidate cannot be classified conclusively as missing market data; leading/trailing gaps remain unknown. | Add reviewed coverage windows and versioned session/holiday expectations before classifying gaps. Keep `GAP_CANDIDATE`/WAIT states until human review; never fill gaps automatically. |
| DQ-04 | **PARTIALLY IMPLEMENTED IN THIS BRANCH; SOURCE-VINTAGE EVIDENCE PENDING** | `evaluate_event_risk` retains the calendar import-age guard and now independently checks `observed_at_utc` for each applicable SCHEDULED/RESCHEDULED event; default maximum event-observation age is 72 hours and stale events produce `WAIT_EVENT_STATUS_STALE`. | A fresh local import timestamp can no longer make an old scheduled-event observation appear fresh, but the schema still has no publisher snapshot ID/publication-vintage field or per-source completeness proof. | Keep import and event-observation ages distinct; add publisher snapshot/publication version and reviewed source/currency coverage evidence before treating the calendar as complete or verified. |
| DQ-05 | **IMPLEMENTED GUARD; OPERATOR REGISTRY STILL REQUIRED** | `validate_calendar_source_registry` checks each event's exact `source_id` against an operator-supplied allowlist of exact HTTPS hostnames; it rejects unapproved IDs, host mismatches, credentials in URLs and nonstandard ports. | A manually supplied mapping can still be wrong or stale; host matching does not authenticate article/event content or publisher identity cryptographically. | Maintain the mapping from reviewed official publisher evidence, review changes manually, and retain `UNVERIFIED_IMPORT`. Never infer approval from a successful parser or host match alone. |
| DQ-06 | **PARTIALLY IMPLEMENTED** | News article validation now requires HTTPS. `build_news_provenance_envelope` records publisher ID, publication/observation UTC, canonical normalized-content SHA-256 and classification provenance. Currency tags are normalized but not yet checked against a complete ISO 4217 plus project-symbol registry. | HTTPS and a content hash do not prove publisher authenticity, licence, completeness or truth; currency tags may still be malformed or represent symbols rather than ISO currencies. | Add a reviewed currency/symbol registry before treating tags as canonical. Keep provenance unverified and require human source review. |
| DQ-07 | **PARTIALLY IMPLEMENTED** | TFF now rejects any row whose report date is later than the UTC import date. It still records raw-file hash and `UNVERIFIED_IMPORT` only; CFTC publication timestamp, report vintage/revision and operator source attestation are not part of the import envelope. | A date-valid file can still be mislabeled, altered or imported from a nonofficial copy. | Capture the exact official report URL, publication timestamp/vintage and operator retrieval attestation in a separate evidence record; never promote on parser success. |
| DQ-08 | **PARTIALLY IMPLEMENTED; PERCENTAGE RECONCILIATION BLOCKED ON FORMAL METHOD** | BPR now rejects a report date later than import date. Percentages remain range-checked only. The CFTC BPR explanatory notes describe aggregate gross positions and report dates/publication cadence but do not specify a precise displayed-percent rounding algorithm or tolerance. | Applying an assumed rounding rule may reject valid official rows or accept inconsistent data. | Keep published percentages informational/unverified until the exact calculation and rounding convention is documented by an authoritative CFTC specification or confirmed sample methodology. Then add boundary tests. |
| DQ-09 | **IMPLEMENTED PROVENANCE CONTRACT** | News provenance envelope requires a declared `PUBLISHER`, `EDITOR` or `MODEL` classification method; editor labels require reviewer reference, model labels require model version, and optional confidence must be finite and within 0–1. Sentiment is explicitly `CONTEXT_ONLY`; output remains `NO_TRADE`. | Provenance values are operator assertions, not cryptographic proof that a named reviewer/model produced the classification or that confidence is calibrated. | Retain reviewer/model evidence externally in the local audit trail; never interpret confidence as calibrated probability or use sentiment alone as a trade signal. |

### 13.2 Existing test coverage observed

- OHLC tests cover exact schema ordering, closed-bar flag, UTC syntax, OHLC envelope, duplicate idempotency/conflict, tick-volume semantics and research-only output.
- Economic-calendar tests cover required/invalid fields, UTC/timezone handling, numeric finiteness, duplicate IDs, status/revision constraints, stale import age, stale per-event observation despite a recent import, event-window vetoes, and exact-host source-registry allowlist failures.
- News provenance tests cover HTTPS-only article URLs, publication/observation ordering, editor/model provenance requirements, confidence bounds, content hashing and context-only sentiment.
- CFTC date tests cover future report-date rejection for TFF and BPR imports.
- TFF tests cover official-header aliases, required columns, counts, duplicate conflicts, import timestamp and nonzero open interest.
- BPR tests cover row layout, U.S./non-U.S. aggregate groups, total arithmetic, dates, percentages, position bounds and duplicate bank types.
- News schema review now enforces HTTPS and adds a separate provenance envelope; the legacy article object remains compatible, and no canonical currency registry is claimed.

The new OHLC schema-v2 test coverage addresses parser-side DQ-01/DQ-02 controls and adds interval-gap candidates, stale-data waits and conflict quarantine. DQ-04 has an event-observation freshness guard; DQ-05 has an exact-host manual allowlist check; DQ-06/DQ-09 have news HTTPS and provenance contracts; DQ-07/DQ-08 reject future report dates. Remaining DQ work includes reviewed publisher-vintage/coverage evidence, canonical currency registry, formal BPR percentage rounding methodology, and operator-defined OHLC coverage/session calendars. No GitHub CI result establishes MT5 terminal behaviour, cryptographic broker identity, server-time/DST correctness, official-source authenticity or source licensing.

### 13.3 Safe implementation order

1. **DQ-01/DQ-02 implementation is present in PR #191**: schema-v2 identity partitioning, legacy-v1 quarantine, offset evidence fields and validity-window checks. Remaining work is operator verification against the real terminal/server and DST-boundary validation; CI alone cannot provide that evidence.
2. **DQ-03 is partially implemented in PR #191**: gap candidates, stale/future classifications and conflict quarantine exist. Define reviewed coverage windows plus session/holiday expectations before classifying gaps conclusively; leading/trailing coverage remains unknown.
3. DQ-04 event-observation freshness guard and DQ-05 exact-host manual source registry check are implemented; publisher snapshot/version and completeness evidence remain operator-reviewed work.
4. DQ-06/DQ-09 news HTTPS and classification provenance contracts are implemented; canonical currency/symbol registry and independent reviewer/model attestations remain.
5. DQ-07/DQ-08 future report-date rejection is implemented for TFF/BPR. BPR percentage reconciliation remains blocked until CFTC publishes or confirms the exact rounding method; do not guess a tolerance.

Until these blockers are implemented and tested, cross-broker OHLC files and unverified legacy OHLC must not be used for broker-specific strategy validation. Existing execution locks remain mandatory; every research output remains NO_TRADE and execution_allowed=false.


## 14. OHLC schema v2 implementation status (2026-12-09)

The implementation branch `feat/ohlc-v2-broker-identity-2026-12-09` carries the schema-v2 migration. PR #191 is based on the source-register branch used by PR #190, so the PRs have a dependency relationship and must be reviewed/merged in order; this is not an independent branch from `main`.

Implemented in code on this branch:
- The MT5 exporter requires operator-supplied `broker_server_id`, `terminal_instance_id`, an offset-evidence reference, verification timestamp, and UTC validity bounds. It writes the 20-column schema-v2 file `closed_ohlc_v2.csv`; old v1 files are not appended to.
- The Python importer accepts exact v2 headers only, rejects v1 with an explicit legacy-quarantine error, validates identity labels and offset-evidence fields, checks that each bar lies within the declared offset-validity interval, and groups by broker/terminal/symbol/timeframe.
- Technical research reports carry the identity labels and remain `OPERATOR_ASSERTED_UNVERIFIED`, `NO_TRADE`, and `execution_allowed=false`.
- Multi-timeframe candle context now partitions by broker and terminal. Reports without identity stay in an explicit `LEGACY_UNSCOPED` bucket and cannot be merged with identified reports.
- The local report CLI displays broker/terminal identity for every report group.

Important limitations:
- Operator-supplied identity labels are not authenticated broker identity. Human verification against the actual MT5 terminal/server is still required.
- The exporter uses one configured offset per run/file. DST changes require a separate evidenced configuration/export; it does not infer historical DST.
- MQL5 compilation and MT5 runtime validation have not been performed by GitHub CI.
- This is not a feed connection, not broker onboarding, not Strategy Tester evidence and not permission to trade.


### 14.1 OHLC historical quality audit extension

The schema-v2 branch now performs a bounded, local quality review after parsing:
- Adjacent candle open times are compared against the timeframe interval, within each broker/terminal/symbol/timeframe group only.
- An interval larger than the nominal timeframe is recorded as `UNEXPLAINED_INTERVAL_GAP_CANDIDATE`; it is not asserted to be a missing trading candle because weekends, sessions, holidays and broker maintenance are not modelled.
- A group with a recent last bar and one or more interval candidates receives `data_quality=GAP_CANDIDATE` and `analysis_state=WAIT_GAP_REVIEW`. Old data receives `STALE` / `WAIT_STALE_OHLC`. A last bar later than the report's as-of time fails closed and the audit classifies it as `FUTURE`.
- Conflicting duplicate candles are quarantined as `CONFLICTED`; malformed input is `INVALID`.
- For a single broker/terminal/symbol/timeframe series, overlapping UTC-offset evidence validity windows that assert different offsets are rejected. Non-overlapping offset segments may coexist in one manually assembled history only when each candle falls within its own evidence-backed validity interval.
- No interpolation, forward-fill, synthetic candle generation or automatic repair occurs. Leading/trailing missing coverage is not inferable without an operator-declared expected coverage window.
- Every resulting report remains `NO_TRADE` and `execution_allowed=false`.

These checks are parser-side diagnostics, not proof of data completeness or broker history integrity. Market-session calendars and human review are still required before treating any candidate interval as a true data gap.

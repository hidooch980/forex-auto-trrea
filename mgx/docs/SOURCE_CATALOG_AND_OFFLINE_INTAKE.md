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

Exact CSV header (already documented in `docs/MGX_MT5_CLOSED_OHLC_EXPORT_STAGE3.md`):

```csv
schema_version,source,symbol,timeframe,bar_open_utc,server_utc_offset_seconds,open,high,low,close,tick_volume,volume_kind,bar_closed,captured_at_utc
```

- Required values: schema `1`; source `MT5_TERMINAL`; `bar_closed=true`; `volume_kind=BROKER_TICK`; timestamps UTC; timeframes M5, M15, M30, H1, H4, D1, W1.
- The broker-server UTC offset must be explicitly established for the historical period. Do not guess DST or treat a default zero offset as verified.
- A header-only CSV is a template, not an importable dataset: the parser correctly rejects a file with no candles.
- Tick volume is broker tick activity, not consolidated spot-FX volume or exchange traded volume.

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
- New York Fed FX Volume Survey: https://www.newyorkfed.org/fxc/fx-volume-survey\n- IANA Time Zone Database: https://www.iana.org/time-zones\n- CME FX Daily Volume and Open Interest: https://www.cmegroup.com/market-data/browse-data/fx-volume.html
- FCA Financial Services Register: https://www.fca.org.uk/firms/financial-services-register
- NFA BASIC: https://www.nfa.futures.org/basicnet/
- FTMO rules: https://ftmo.com/en/


## 10. Legacy example-file warning

- Root `news_calendar.example.csv` currently has the legacy four-column header `time,currency,impact,title`; it does **not** match `mgx/economic_calendar.py` and must not be supplied to that importer.
- `apps/control_center/data/economic_calendar.example.csv` contains an illustrative row with an `example.invalid` URL; it is a UI/schema illustration, not a real event or an acceptable source record.
- The canonical calendar contract remains the required 11-column header in section 2.2. No live or sample event has been inserted by this change.

# MGX External Data Source Registry — 2026-12-11

## Purpose

The registry is a governance catalogue for possible external sources. It records source identity, public base URL, data categories, intended access method, legal/terms review and verification evidence. It does not fetch, scrape, poll, subscribe to, or authenticate with any source.

## Candidate sources

Every entry below is a recommendation only. All begin as `NOT_CONFIGURED`; none is an active feed. Exchange-specific crypto prices are not a substitute for consolidated market data, and secondary historical price sources must not be treated as broker-executable quotes.

| Source ID | Candidate | Intended coverage | Intended access | Initial status |
|---|---|---|---|---|
| `trading_economics` | Trading Economics | Macro data, economic calendar | Manual until API rights/quotas reviewed | NOT_CONFIGURED |
| `forex_factory` | Forex Factory | FX calendar, news context | Manual; automated access requires review | NOT_CONFIGURED |
| `investing_com` | Investing.com | Market news, calendar | Manual; licensing/access review required | NOT_CONFIGURED |
| `coingecko` | CoinGecko | Crypto market data | API candidate; plan/limits/data rights review | NOT_CONFIGURED |
| `coinmarketcap` | CoinMarketCap | Crypto market data | API candidate; plan/limits/data rights review | NOT_CONFIGURED |
| `reuters_markets` | Reuters Markets | Financial news, macro context | Manual; redistribution rights review | NOT_CONFIGURED |
| `federal_reserve` | Federal Reserve | US rates and monetary policy | Manual primary-source review | NOT_CONFIGURED |
| `ecb` | European Central Bank | Euro-area monetary policy | Manual primary-source review; API host `data-api.ecb.europa.eu` | NOT_CONFIGURED |
| `cftc` | CFTC | Derivatives positioning/regulatory data | Public Reporting API candidate; weekly report cadence and terms review | NOT_CONFIGURED |
| `fred` | FRED | US macroeconomic time series | API candidate; key/attribution/limits review | NOT_CONFIGURED |
| `imf_data` | IMF Data | International macroeconomic datasets | Manual candidate; dataset terms/cadence review | NOT_CONFIGURED |
| `world_bank` | World Bank Data | Global development and macro indicators | API host `api.worldbank.org`; terms/attribution/cadence review | NOT_CONFIGURED |
| `bis` | Bank for International Settlements | FX, central-bank and derivatives statistics | Manual candidate; publication/reuse review | NOT_CONFIGURED |
| `bank_of_england` | Bank of England | GBP monetary policy and statistics | Manual primary-source review | NOT_CONFIGURED |
| `bank_of_japan` | Bank of Japan | JPY monetary policy and statistics | Manual primary-source review | NOT_CONFIGURED |
| `snb` | Swiss National Bank | CHF monetary policy and statistics | Manual primary-source review | NOT_CONFIGURED |
| `rba` | Reserve Bank of Australia | AUD monetary policy and statistics | Manual primary-source review | NOT_CONFIGURED |
| `gdelt` | GDELT Project | Global event/news metadata | API host `api.gdeltproject.org`; coverage/attribution/limits review | NOT_CONFIGURED |
| `binance` | Binance Market Data | Exchange-specific crypto prices/order books | API candidate; regional/API terms review | NOT_CONFIGURED |
| `kraken` | Kraken Markets | Exchange-specific crypto market data | API candidate; regional/API terms review | NOT_CONFIGURED |
| `coinbase_exchange` | Coinbase Exchange | Exchange-specific crypto market data | API candidate; product/API terms review | NOT_CONFIGURED |
| `dukascopy` | Dukascopy Historical Data | Historical FX/CFD prices | Manual candidate; coverage/timezone/redistribution review | NOT_CONFIGURED |
| `cme_group` | CME Group | Listed futures and FX derivatives | Manual candidate; entitlements/licensing review | NOT_CONFIGURED |
| `nasdaq_data_link` | Nasdaq Data Link | Licensed financial and macro datasets | API candidate; per-dataset price/license/limits review | NOT_CONFIGURED |
| `stooq` | Stooq | Secondary historical market prices | Manual candidate; coverage/delay/reuse review | NOT_CONFIGURED |

## Status semantics

- `NOT_CONFIGURED`: candidate only; no connection or successful fetch is claimed.
- `CONNECTED`: a provider adapter has been configured and connectivity evidence is recorded.
- `TESTED`: connectivity and contract/freshness checks have been exercised with recorded evidence.
- `STALE`: a previously verified source has exceeded its freshness policy.
- `FAILED`: last verification failed or the source was disabled after a failure.

A source may not move to CONNECTED/TESTED/STALE without both terms review and explicit verification evidence ID, timestamped in UTC. These fields are metadata assertions; a trusted operational workflow must authenticate and preserve the evidence before production use.

## Implementation

- `mgx/source_registry.py` defines immutable source records, candidate catalogue, URL/category/method validation and status summary.
- `mgx/tests/test_source_registry.py` checks default-off status, evidence gates, HTTPS-only URLs, duplicate identities and invalid metadata.
- Authenticated read-only `GET /api/mgx/sources/status` exposes the catalogue and status counts to Control Center roles; it explicitly reports collection and network requests as disabled.
- All 25 catalogue entries remain NOT_CONFIGURED; a connectivity probe does not promote registry status or make data eligible for MGX research.
- `mgx/public_source_probe.py` adds bounded, read-only connectivity probes for four public endpoints: World Bank V2 (one US GDP observation), GDELT DOC 2.0 (up to 10 recent central-bank news metadata records), ECB SDMX (one EUR/USD reference-rate observation), and CFTC Public Reporting TFF Futures-Only (one latest row with all positioning columns schema-checked). Requests use a 15-second timeout and 2 MB response cap; each source fails independently.
- `mgx/tests/test_public_source_probe.py` covers response normalization, CFTC field/date/numeric validation, isolated failures, report invariants and response-size limits.
- `.github/workflows/mgx-public-source-probes.yml` provides manual dispatch and a six-hour schedule. Scheduled runs execute only after this workflow is present on the repository default branch; the current Draft PR branch is not a continuously running service. A manual run can be dispatched against the feature branch from GitHub Actions.
- The workflow uploads a 14-day JSON report artifact. Probe results are connectivity samples only: they are not yet ingested into GFIMAC/MGXCore, do not establish full source coverage, and do not change source registry statuses. The CFTC row is a weekly futures-only aggregate, not a live OTC FX position feed or a full report import. No credentials or paid APIs are used by these four probes.
- `mgx/source_adapters.py` defines a provider-neutral typed observation contract with canonical payload hashing, source/category binding, verification evidence and UTC/freshness checks. It is validation-only; no HTTP client, provider-specific adapter, polling, scraping, credentials or live status probes are implemented.
- `mgx/tests/test_source_adapters.py` covers source identity/category, review gates, payload integrity, stale/future timestamps and malformed payloads.
- No provider is selected or legally cleared by this registry. CFTC connectivity does not constitute a terms/licensing review or verify publication provenance. Terms of service, data licensing/redistribution, jurisdiction, rate limits, API quotas, historical depth, symbol coverage and outage behavior must be reviewed source by source.

## Next controlled integration sequence

1. Select one source for one narrow data domain; keep all others disabled.
2. Review official terms, API policy, redistribution rights, jurisdiction, costs and quotas.
3. Use the typed observation contract as the validation boundary; define provider-specific normalization, source timestamp semantics, symbol mapping, rate limits and provenance fields.
4. Store credentials only in an owner-controlled local secret store; never commit them.
5. Add deterministic fixtures and tests for malformed payloads, stale data, duplicate/replayed records, outages and rate limiting.
6. Verify real connectivity in an explicitly approved environment and attach evidence; only then update status.
7. Route source records through existing data-quality and provenance gates before MGXCore analysis.

No source may bypass provenance, data-quality, risk veto or WAIT/NO_TRADE behavior. Provider connectivity never grants order authority.

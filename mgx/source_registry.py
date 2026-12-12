"""Governed catalogue of candidate external data sources.

This is metadata only: it performs no network requests, scraping, API calls,
credential handling, polling, or provider health checks. Candidate sources
start NOT_CONFIGURED and cannot be represented as connected without explicit
review and auditable verification evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import urlsplit


STATUSES = {"NOT_CONFIGURED", "CONNECTED", "TESTED", "STALE", "FAILED"}
ACCESS_METHODS = {"API", "RSS", "MANUAL"}
SOURCE_CATEGORIES = {
    "macro", "economic_calendar", "forex_news", "market_news",
    "crypto_market", "monetary_policy", "derivatives_positioning",
    "fx_market_data", "market_prices", "exchange_market_data",
}


class SourceRegistryError(ValueError):
    """Invalid or unsafe data-source registry metadata."""


@dataclass(frozen=True)
class SourceDefinition:
    source_id: str
    name: str
    base_url: str
    categories: tuple[str, ...]
    access_method: str
    status: str = "NOT_CONFIGURED"
    terms_reviewed: bool = False
    connectivity_verified: bool = False
    verification_evidence_id: str | None = None
    last_verified_at_utc: str | None = None
    notes: str = ""


# Candidate catalogue only. None of these entries implies active collection.
CANDIDATE_SOURCES = (
    SourceDefinition("trading_economics", "Trading Economics", "https://tradingeconomics.com/",
                     ("macro", "economic_calendar"), "MANUAL",
                     notes="Candidate macro/calendar source; API terms and quotas require review."),
    SourceDefinition("forex_factory", "Forex Factory", "https://www.forexfactory.com/",
                     ("economic_calendar", "forex_news"), "MANUAL",
                     notes="Candidate calendar/news context; automated access and terms require review."),
    SourceDefinition("investing_com", "Investing.com", "https://www.investing.com/",
                     ("market_news", "economic_calendar"), "MANUAL",
                     notes="Candidate market/news context; licensing and automated access require review."),
    SourceDefinition("coingecko", "CoinGecko", "https://www.coingecko.com/",
                     ("crypto_market",), "API",
                     notes="Candidate crypto market source; API plan, limits and data rights require review."),
    SourceDefinition("coinmarketcap", "CoinMarketCap", "https://coinmarketcap.com/",
                     ("crypto_market",), "API",
                     notes="Candidate crypto market source; API plan, limits and data rights require review."),
    SourceDefinition("reuters_markets", "Reuters Markets", "https://www.reuters.com/markets/",
                     ("market_news", "macro"), "MANUAL",
                     notes="Candidate financial-news source; redistribution and access rights require review."),
    SourceDefinition("federal_reserve", "Federal Reserve", "https://www.federalreserve.gov/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary US monetary-policy source."),
    SourceDefinition("ecb", "European Central Bank", "https://www.ecb.europa.eu/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary euro-area monetary-policy source."),
    SourceDefinition("cftc", "CFTC Public Reporting", "https://publicreporting.cftc.gov/",
                     ("derivatives_positioning", "macro"), "MANUAL",
                     notes="Candidate US derivatives/regulatory source; COT publication cadence must be respected."),
    SourceDefinition("fred", "Federal Reserve Economic Data (FRED)", "https://fred.stlouisfed.org/",
                     ("macro", "monetary_policy"), "API",
                     notes="Candidate macro time-series source; API key policy, attribution and usage limits require review."),
    SourceDefinition("imf_data", "IMF Data", "https://www.imf.org/en/Data",
                     ("macro",), "MANUAL",
                     notes="Candidate international macroeconomic datasets; dataset-specific licensing and update cadence require review."),
    SourceDefinition("world_bank", "World Bank Data", "https://api.worldbank.org/",
                     ("macro",), "API",
                     notes="Candidate development and macro indicators; API terms, attribution and series cadence require review."),
    SourceDefinition("bis", "Bank for International Settlements", "https://www.bis.org/",
                     ("macro", "derivatives_positioning"), "MANUAL",
                     notes="Candidate central-bank, FX and derivatives statistics; publication frequency and reuse terms require review."),
    SourceDefinition("bank_of_england", "Bank of England", "https://www.bankofengland.co.uk/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary GBP monetary-policy and statistics source."),
    SourceDefinition("bank_of_japan", "Bank of Japan", "https://www.boj.or.jp/en/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary JPY monetary-policy and statistics source."),
    SourceDefinition("snb", "Swiss National Bank", "https://www.snb.ch/en/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary CHF monetary-policy and statistics source."),
    SourceDefinition("rba", "Reserve Bank of Australia", "https://www.rba.gov.au/",
                     ("monetary_policy", "macro"), "MANUAL",
                     notes="Candidate primary AUD monetary-policy and statistics source."),
    SourceDefinition("gdelt", "GDELT Project", "https://www.gdeltproject.org/",
                     ("market_news", "macro"), "API",
                     notes="Candidate global event/news metadata; coverage, attribution, rate limits and data semantics require review."),
    SourceDefinition("binance", "Binance Market Data", "https://www.binance.com/",
                     ("crypto_market", "exchange_market_data"), "API",
                     notes="Candidate exchange-specific crypto prices/order-book data; regional availability, API terms and market scope require review."),
    SourceDefinition("kraken", "Kraken Markets", "https://www.kraken.com/",
                     ("crypto_market", "exchange_market_data"), "API",
                     notes="Candidate exchange-specific crypto market data; API terms, regional availability and symbol mapping require review."),
    SourceDefinition("coinbase_exchange", "Coinbase Exchange", "https://www.coinbase.com/",
                     ("crypto_market", "exchange_market_data"), "API",
                     notes="Candidate exchange-specific crypto market data; product/API terms, regional availability and symbol mapping require review."),
    SourceDefinition("dukascopy", "Dukascopy Historical Data", "https://www.dukascopy.com/",
                     ("fx_market_data", "market_prices"), "MANUAL",
                     notes="Candidate historical FX/CFD data source; instrument coverage, timezone, spread model and redistribution terms require review."),
    SourceDefinition("cme_group", "CME Group", "https://www.cmegroup.com/",
                     ("market_prices", "derivatives_positioning"), "MANUAL",
                     notes="Candidate listed futures and FX derivatives source; delayed/real-time entitlements and licensing require review."),
    SourceDefinition("nasdaq_data_link", "Nasdaq Data Link", "https://data.nasdaq.com/",
                     ("macro", "market_prices"), "API",
                     notes="Candidate dataset marketplace; each dataset has separate license, price, update and API limits requiring review."),
    SourceDefinition("stooq", "Stooq", "https://stooq.com/",
                     ("fx_market_data", "market_prices"), "MANUAL",
                     notes="Candidate secondary historical price source; coverage, delays, adjustment rules and reuse terms require review."),

)


def _utc_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise SourceRegistryError("last_verified_at_utc must be an ISO-8601 UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SourceRegistryError("last_verified_at_utc is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise SourceRegistryError("last_verified_at_utc must be UTC")
    return parsed.astimezone(timezone.utc)


def validate_source(source: SourceDefinition) -> None:
    if not isinstance(source, SourceDefinition):
        raise SourceRegistryError("source must be a SourceDefinition")
    for field in ("source_id", "name", "base_url", "access_method", "status"):
        value = getattr(source, field)
        if not isinstance(value, str) or not value.strip():
            raise SourceRegistryError(f"{field} must be a non-empty string")
    if source.access_method not in ACCESS_METHODS:
        raise SourceRegistryError("unsupported access_method")
    if source.status not in STATUSES:
        raise SourceRegistryError("unsupported source status")
    parsed = urlsplit(source.base_url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.port not in (None, 443)):
        raise SourceRegistryError("base_url must be a public HTTPS URL without credentials, query or fragment")
    if not source.categories or any(category not in SOURCE_CATEGORIES for category in source.categories):
        raise SourceRegistryError("categories must be a non-empty list of known categories")
    if len(set(source.categories)) != len(source.categories):
        raise SourceRegistryError("categories must not contain duplicates")

    if source.status == "NOT_CONFIGURED":
        if source.connectivity_verified or source.verification_evidence_id or source.last_verified_at_utc:
            raise SourceRegistryError("NOT_CONFIGURED source cannot carry connectivity verification")
    elif source.status in {"CONNECTED", "TESTED", "STALE"}:
        if not source.terms_reviewed:
            raise SourceRegistryError("terms review is required before a source can be connected")
        if not source.connectivity_verified or not source.verification_evidence_id:
            raise SourceRegistryError("verified evidence is required for connected source states")
        _utc_timestamp(source.last_verified_at_utc)
    elif source.status == "FAILED":
        if source.last_verified_at_utc is not None:
            _utc_timestamp(source.last_verified_at_utc)


def validate_catalogue(sources: Iterable[SourceDefinition]) -> tuple[SourceDefinition, ...]:
    try:
        items = tuple(sources)
    except TypeError as exc:
        raise SourceRegistryError("sources must be iterable") from exc
    if not items:
        raise SourceRegistryError("source catalogue must not be empty")
    ids: set[str] = set()
    hosts: set[str] = set()
    for source in items:
        validate_source(source)
        if source.source_id in ids:
            raise SourceRegistryError(f"duplicate source_id: {source.source_id}")
        ids.add(source.source_id)
        host = urlsplit(source.base_url).hostname.casefold()
        if host in hosts:
            raise SourceRegistryError(f"duplicate source host: {host}")
        hosts.add(host)
    return items


def source_status_summary(sources: Iterable[SourceDefinition]) -> dict[str, int]:
    items = validate_catalogue(sources)
    return {status: sum(item.status == status for item in items) for status in sorted(STATUSES)}

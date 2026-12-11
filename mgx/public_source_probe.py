"""Bounded read-only probes for selected public MGX data sources.

This module only retrieves a small public sample for connectivity/reporting.
It does not promote registry status, persist trading inputs, or grant execution.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

MAX_RESPONSE_BYTES = 2_000_000
TIMEOUT_SECONDS = 15
USER_AGENT = "MGX-Research-SourceProbe/1.0 (+read-only; contact: repository-maintainer)"


class SourceProbeError(RuntimeError):
    """A public source probe failed safely."""


def _get_json(url: str) -> Any:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise SourceProbeError(f"unexpected HTTP status: {response.status}")
            content_type = response.headers.get("Content-Type", "").lower()
            if "json" not in content_type:
                raise SourceProbeError("provider did not return JSON")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SourceProbeError(f"provider request failed: {type(exc).__name__}") from exc
    if len(body) > MAX_RESPONSE_BYTES:
        raise SourceProbeError("provider response exceeded size limit")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceProbeError("provider response was not valid UTF-8 JSON") from exc


def probe_world_bank() -> dict[str, Any]:
    """Fetch one public US GDP observation from the World Bank V2 API."""
    query = urllib.parse.urlencode({"format": "json", "per_page": "1", "date": "2024"})
    url = ("https://api.worldbank.org/v2/country/USA/indicator/NY.GDP.MKTP.CD?"
           + query)
    payload = _get_json(url)
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise SourceProbeError("World Bank response shape was unexpected")
    rows = payload[1]
    if not rows or not isinstance(rows[0], dict) or rows[0].get("value") is None:
        raise SourceProbeError("World Bank returned no GDP observation for the selected period")
    row = rows[0]
    return {
        "source_id": "world_bank",
        "category": "macro",
        "record_id": f"USA.NY.GDP.MKTP.CD.{row.get('date')}",
        "observed_period": str(row.get("date")),
        "indicator": "NY.GDP.MKTP.CD",
        "country": "USA",
        "value": row["value"],
        "unit": "current US dollars",
        "source_url": url,
    }


def probe_gdelt() -> dict[str, Any]:
    """Fetch a small, recent public news sample from GDELT DOC 2.0."""
    query = urllib.parse.urlencode({
        "query": '"Federal Reserve" OR "European Central Bank"',
        "mode": "ArtList", "format": "json", "maxrecords": "10",
        "timespan": "1d", "sort": "DateDesc",
    })
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + query
    payload = _get_json(url)
    if not isinstance(payload, dict) or not isinstance(payload.get("articles", []), list):
        raise SourceProbeError("GDELT response shape was unexpected")
    articles = []
    for item in payload.get("articles", [])[:10]:
        if not isinstance(item, dict):
            continue
        articles.append({
            "title": item.get("title"),
            "url": item.get("url"),
            "domain": item.get("domain"),
            "language": item.get("language"),
            "source_country": item.get("sourceCountry"),
            "seen_date": item.get("seendate"),
        })
    return {
        "source_id": "gdelt",
        "category": "market_news",
        "record_count": len(articles),
        "articles": articles,
        "source_url": url,
    }


def probe_ecb() -> dict[str, Any]:
    """Fetch one latest EUR/USD reference-rate observation from ECB SDMX."""
    query = urllib.parse.urlencode({"lastNObservations": "1", "format": "jsondata"})
    url = "https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?" + query
    payload = _get_json(url)
    try:
        datasets = payload["data"]["dataSets"]
        series = datasets[0]["series"]
        first_series = next(iter(series.values()))
        observations = first_series["observations"]
        first_observation = next(iter(observations.items()))
        dimensions = payload["data"]["structure"]["dimensions"]["observation"]
        time_dimension = next(d for d in dimensions if d.get("id") == "TIME_PERIOD")
        period_index = int(first_observation[0])
        period = time_dimension["values"][period_index]["id"]
        value = first_observation[1][0]
    except (KeyError, IndexError, StopIteration, TypeError, ValueError) as exc:
        raise SourceProbeError("ECB SDMX response shape was unexpected") from exc
    if value is None:
        raise SourceProbeError("ECB returned an empty EUR/USD observation")
    return {
        "source_id": "ecb",
        "category": "market_prices",
        "record_id": f"EXR.D.USD.EUR.SP00.A.{period}",
        "observed_period": period,
        "series": "EXR.D.USD.EUR.SP00.A",
        "value": value,
        "unit": "USD per EUR",
        "source_url": url,
    }


PROBES = {
    "world_bank": probe_world_bank,
    "gdelt": probe_gdelt,
    "ecb": probe_ecb,
}


def run_public_source_probes() -> dict[str, Any]:
    """Run each allowlisted probe independently and return a non-trading report."""
    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "report_type": "connectivity_probe_not_market_signal",
        "execution_allowed": False,
        "sources": {},
    }
    for source_id, probe in PROBES.items():
        try:
            report["sources"][source_id] = {
                "probe_status": "SUCCESS",
                "data": probe(),
            }
        except SourceProbeError as exc:
            report["sources"][source_id] = {
                "probe_status": "FAILED",
                "error": str(exc),
            }
        except Exception as exc:  # Fail closed and avoid leaking provider internals.
            report["sources"][source_id] = {
                "probe_status": "FAILED",
                "error": f"unexpected {type(exc).__name__}",
            }
    report["summary"] = {
        "success": sum(v["probe_status"] == "SUCCESS" for v in report["sources"].values()),
        "failed": sum(v["probe_status"] == "FAILED" for v in report["sources"].values()),
        "registry_promoted": False,
        "ingested_into_research": False,
    }
    return report


if __name__ == "__main__":
    print(json.dumps(run_public_source_probes(), ensure_ascii=False, indent=2))

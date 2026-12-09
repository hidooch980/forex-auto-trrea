"""Strict offline importer for the official CFTC TFF futures-only CSV export.

The importer does not download data, authenticate the file, or mark the source
connected. It preserves the raw-file SHA-256 and treats every import as
UNVERIFIED_IMPORT until an operator verifies provenance and publication context.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import io
import re
from typing import Mapping

from mgx.market_surveillance import (
    COT_FINANCIAL_CATEGORIES,
    InstitutionalPositionSnapshot,
    SurveillanceError,
)

SOURCE_ID = "CFTC_TFF_WEEKLY"
DATASET_ID = "gpe5-46if"
OFFICIAL_DATASET_URL = (
    "https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if"
)
MAX_IMPORT_BYTES = 20 * 1024 * 1024
MAX_IMPORT_ROWS = 100_000

# CFTC Socrata API names and official downloadable CSV headings normalize to
# the same lowercase alphanumeric keys.
_FIELD_ALIASES = {
    "market": ("marketandexchangenames", "contractmarketname"),
    "report_date": ("reportdateasyyyymmdd", "asofdatemmddyyyy"),
    "open_interest": ("openinterestall",),
    "dealer_long": ("dealerpositionslongall",),
    "dealer_short": ("dealerpositionsshortall",),
    "dealer_spread": ("dealerpositionsspreadall",),
    "asset_long": ("assetmgrpositionslong", "assetmgrpositionslongall"),
    "asset_short": ("assetmgrpositionsshort", "assetmgrpositionsshortall"),
    "asset_spread": ("assetmgrpositionsspread", "assetmgrpositionsspreadall"),
    "leveraged_long": ("levmoneypositionslong", "levmoneypositionslongall"),
    "leveraged_short": ("levmoneypositionsshort", "levmoneypositionsshortall"),
    "leveraged_spread": ("levmoneypositionsspread", "levmoneypositionsspreadall"),
    "other_long": ("otherreptpositionslong", "otherreptpositionslongall"),
    "other_short": ("otherreptpositionsshort", "otherreptpositionsshortall"),
    "other_spread": ("otherreptpositionsspread", "otherreptpositionsspreadall"),
    "nonreportable_long": ("nonreptpositionslong", "nonreptpositionslongall"),
    "nonreportable_short": ("nonreptpositionsshort", "nonreptpositionsshortall"),
}


class CFTCImportError(ValueError):
    """Invalid, incomplete, conflicting or out-of-scope CFTC import."""


@dataclass(frozen=True)
class CFTCImportReport:
    source_id: str
    dataset_id: str
    raw_sha256: str
    imported_at_utc: str
    row_count: int
    snapshot_count: int
    report_dates: tuple[str, ...]
    snapshots: tuple[InstitutionalPositionSnapshot, ...]
    provenance_status: str = "UNVERIFIED_IMPORT"
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _header_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.strip().lower())


def _parse_date(value: str) -> str:
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).date().isoformat()
        except ValueError:
            continue
    raise CFTCImportError("report_date_invalid")


def _count(value: str, field: str, *, allow_blank_zero: bool = False) -> int:
    raw = value.strip().replace(",", "")
    if not raw and allow_blank_zero:
        return 0
    if not raw or not re.fullmatch(r"[0-9]+", raw):
        raise CFTCImportError(field + "_must_be_nonnegative_integer")
    number = int(raw)
    if number > 2**63 - 1:
        raise CFTCImportError(field + "_out_of_range")
    return number


def _field_map(headers: list[str]) -> dict[str, str]:
    normalized = {_header_key(name): name for name in headers}
    result: dict[str, str] = {}
    for logical, aliases in _FIELD_ALIASES.items():
        found = [normalized[key] for key in aliases if key in normalized]
        if len(found) != 1:
            raise CFTCImportError("required_or_ambiguous_column:" + logical)
        result[logical] = found[0]
    return result


def import_tff_futures_only_csv(
    raw_csv: str | bytes, *, imported_at_utc: str,
) -> CFTCImportReport:
    """Parse official CFTC TFF futures-only CSV; never treats it as a live feed."""
    if isinstance(raw_csv, bytes):
        raw = raw_csv
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CFTCImportError("csv_must_be_utf8") from exc
    elif isinstance(raw_csv, str):
        decoded = raw_csv
        raw = raw_csv.encode("utf-8")
    else:
        raise CFTCImportError("csv_must_be_text_or_bytes")
    if not raw or len(raw) > MAX_IMPORT_BYTES:
        raise CFTCImportError("csv_empty_or_size_limit_exceeded")
    try:
        imported = datetime.fromisoformat(imported_at_utc.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise CFTCImportError("imported_at_must_be_utc_iso8601") from exc
    if imported.tzinfo is None or imported.utcoffset() != timezone.utc.utcoffset(imported):
        raise CFTCImportError("imported_at_must_be_utc_iso8601")

    reader = csv.DictReader(io.StringIO(decoded, newline=""))
    if not reader.fieldnames:
        raise CFTCImportError("csv_header_missing")
    columns = _field_map(reader.fieldnames)
    category_fields = (
        ("DEALER_INTERMEDIARY", "dealer_long", "dealer_short", "dealer_spread"),
        ("ASSET_MANAGER_INSTITUTIONAL", "asset_long", "asset_short", "asset_spread"),
        ("LEVERAGED_FUNDS", "leveraged_long", "leveraged_short", "leveraged_spread"),
        ("OTHER_REPORTABLE", "other_long", "other_short", "other_spread"),
        ("NONREPORTABLE", "nonreportable_long", "nonreportable_short", None),
    )
    snapshots: dict[tuple[str, str, str], InstitutionalPositionSnapshot] = {}
    source_rows = 0
    for row in reader:
        source_rows += 1
        if source_rows > MAX_IMPORT_ROWS:
            raise CFTCImportError("csv_row_limit_exceeded")
        if None in row:
            raise CFTCImportError("csv_row_has_extra_columns")
        market = (row.get(columns["market"]) or "").strip()
        if not market or len(market) > 256:
            raise CFTCImportError("market_name_missing_or_too_long")
        report_date = _parse_date(row.get(columns["report_date"]) or "")
        if date.fromisoformat(report_date) > imported.date():
            raise CFTCImportError("report_date_after_import_date")
        open_interest = _count(row.get(columns["open_interest"]) or "", "open_interest")
        for category, long_key, short_key, spread_key in category_fields:
            if category not in COT_FINANCIAL_CATEGORIES:
                raise CFTCImportError("internal_cot_category_mapping_invalid")
            long_value = _count(row.get(columns[long_key]) or "", long_key)
            short_value = _count(row.get(columns[short_key]) or "", short_key)
            spread_value = (
                _count(row.get(columns[spread_key]) or "", spread_key)
                if spread_key else 0
            )
            snapshot = InstitutionalPositionSnapshot(
                market=market,
                report_date=report_date,
                category=category,
                long_contracts=long_value,
                short_contracts=short_value,
                spreading_contracts=spread_value,
                open_interest=open_interest,
                source_id=SOURCE_ID,
            )
            try:
                snapshot.validate()
            except SurveillanceError as exc:
                raise CFTCImportError("snapshot_invalid:" + str(exc)) from exc
            key = (market, report_date, category)
            prior = snapshots.get(key)
            if prior is not None and prior != snapshot:
                raise CFTCImportError("conflicting_duplicate_market_report_category")
            snapshots[key] = snapshot
    if source_rows == 0:
        raise CFTCImportError("csv_contains_no_data_rows")
    ordered = tuple(sorted(
        snapshots.values(), key=lambda item: (item.report_date, item.market, item.category)
    ))
    return CFTCImportReport(
        source_id=SOURCE_ID,
        dataset_id=DATASET_ID,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        imported_at_utc=imported.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        row_count=source_rows,
        snapshot_count=len(ordered),
        report_dates=tuple(sorted({item.report_date for item in ordered})),
        snapshots=ordered,
    )

"""Strict offline parser for CFTC Bank Participation Report (BPR) table text.

The public CFTC report is a monthly HTML report, not the weekly TFF CSV.
This parser accepts a pipe-delimited text rendition copied/exported from the
official report table. It never fetches the web, identifies individual banks,
or creates a trade signal. Raw HTML parsing and network polling are deliberately
outside this first intake contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import re

SOURCE_ID = "CFTC_BPR_MONTHLY"
OFFICIAL_INDEX_URL = "https://www.cftc.gov/MarketReports/BankParticipationReports/index.htm"
OFFICIAL_NOTES_URL = "https://www.cftc.gov/MarketReports/BankParticipationReports/ExplanatoryNotes/index.htm"
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 20_000


class BPRImportError(ValueError):
    """Invalid, incomplete, conflicting or out-of-scope BPR import."""


@dataclass(frozen=True)
class BankPosition:
    commodity: str
    report_date: str
    bank_type: str
    bank_count: int | None
    long_contracts: int
    long_percent: Decimal
    short_contracts: int
    short_percent: Decimal
    open_interest: int
    source_id: str = SOURCE_ID


@dataclass(frozen=True)
class BPRImportReport:
    source_id: str
    raw_sha256: str
    imported_at_utc: str
    report_date: str
    row_count: int
    snapshot_count: int
    positions: tuple[BankPosition, ...]
    provenance_status: str = "UNVERIFIED_IMPORT"
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _utc_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise BPRImportError("imported_at_must_be_utc_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise BPRImportError("imported_at_must_be_utc_iso8601")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _date(value: str) -> str:
    raw = value.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    raise BPRImportError("report_date_invalid")


def _integer(value: str, field: str, *, blank_allowed: bool = False) -> int | None:
    raw = value.strip().replace(",", "")
    if not raw and blank_allowed:
        return None
    if not raw or not re.fullmatch(r"[0-9]+", raw):
        raise BPRImportError(field + "_must_be_nonnegative_integer")
    result = int(raw)
    if result > 2**63 - 1:
        raise BPRImportError(field + "_out_of_range")
    return result


def _percent(value: str, field: str) -> Decimal:
    raw = value.strip().replace("%", "")
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise BPRImportError(field + "_invalid_decimal")
    if not result.is_finite() or result < 0 or result > 100:
        raise BPRImportError(field + "_out_of_range")
    return result


def import_bpr_table_text(
    raw_text: str | bytes, *, report_date: str, imported_at_utc: str,
) -> BPRImportReport:
    """Parse pipe-delimited rows copied from an official CFTC BPR report.

    Each data row has eight cells:
    commodity | bank type | bank count | long | long % | short | short % | open interest.
    A commodity is repeated only on its U.S. row; the following NON U.S. row
    may leave commodity and open interest blank. The aggregate/total row has
    blank commodity and bank type and is validated but not emitted.
    """
    if isinstance(raw_text, bytes):
        raw = raw_text
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BPRImportError("text_must_be_utf8") from exc
    elif isinstance(raw_text, str):
        decoded = raw_text
        raw = raw_text.encode("utf-8")
    else:
        raise BPRImportError("text_must_be_text_or_bytes")
    if not raw or len(raw) > MAX_IMPORT_BYTES:
        raise BPRImportError("text_empty_or_size_limit_exceeded")
    as_of = _date(report_date)
    imported = _utc_timestamp(imported_at_utc)
    if date.fromisoformat(as_of) > datetime.fromisoformat(imported.replace("Z", "+00:00")).date():
        raise BPRImportError("report_date_after_import_date")
    rows = [line.strip() for line in decoded.splitlines() if "|" in line]
    if not rows:
        raise BPRImportError("pipe_delimited_table_rows_missing")
    parsed_rows = []
    for line in rows:
        parts = line.strip().split("|")
        if len(parts) == 9 and not parts[0].strip() and not parts[-1].strip():
            parts = parts[1:-1]
        if len(parts) == 7 and (
            parts[0].strip().upper().replace(".", "").replace(" ", "") in ("US", "NONUS")
            or not parts[0].strip()
        ):
            parts = [""] + parts
        cells = [cell.strip() for cell in parts]
        if len(cells) != 8:
            # Header/footer lines are ignored only when they are clearly not
            # data; malformed lines that resemble bank rows are rejected.
            if any(token in line.upper() for token in ("U.S.", "NON U.S.", "COMMODITY")):
                raise BPRImportError("table_row_must_have_eight_cells")
            continue
        if cells[0].upper() == "COMMODITY" or cells[1].upper() == "BANK TYPE":
            continue
        parsed_rows.append(cells)
        if len(parsed_rows) > MAX_IMPORT_ROWS:
            raise BPRImportError("table_row_limit_exceeded")
    if not parsed_rows:
        raise BPRImportError("table_contains_no_data_rows")

    positions: dict[tuple[str, str, str], BankPosition] = {}
    current_commodity = ""
    current_oi: int | None = None
    group: dict[str, BankPosition] = {}
    for cells in parsed_rows:
        commodity_cell, bank_label, count_raw, long_raw, long_pct_raw, short_raw, short_pct_raw, oi_raw = cells
        label = re.sub(r"\s+", "", bank_label.upper().replace(".", ""))
        if commodity_cell:
            if current_commodity and group:
                raise BPRImportError("incomplete_market_group")
            current_commodity = commodity_cell.strip()
            current_oi = _integer(oi_raw, "open_interest")
            if not current_commodity or len(current_commodity) > 256:
                raise BPRImportError("commodity_name_invalid")
            if current_oi is None or current_oi <= 0:
                raise BPRImportError("open_interest_must_be_positive")
        elif label in ("US", "NONUS"):
            if not current_commodity:
                raise BPRImportError("bank_row_missing_commodity_context")
            if oi_raw:
                raise BPRImportError("unexpected_open_interest_on_continuation_row")
        elif not label:
            # Combined total row: verify arithmetic against the two published
            # groups where both exist, then close the market group.
            if not current_commodity or not group:
                raise BPRImportError("orphan_total_row")
            total_long = _integer(long_raw, "total_long")
            total_short = _integer(short_raw, "total_short")
            if total_long != sum(x.long_contracts for x in group.values()):
                raise BPRImportError("total_long_mismatch")
            if total_short != sum(x.short_contracts for x in group.values()):
                raise BPRImportError("total_short_mismatch")
            current_commodity = ""
            current_oi = None
            group = {}
            continue
        else:
            raise BPRImportError("bank_type_invalid")

        bank_type = "US_BANKS" if label == "US" else "NON_US_BANKS"
        if bank_type in group:
            raise BPRImportError("duplicate_bank_type_for_market")
        count = _integer(count_raw, "bank_count", blank_allowed=True)
        long_value = _integer(long_raw, "long_contracts")
        short_value = _integer(short_raw, "short_contracts")
        if long_value is None or short_value is None:
            raise BPRImportError("position_count_missing")
        item = BankPosition(
            commodity=current_commodity,
            report_date=as_of,
            bank_type=bank_type,
            bank_count=count,
            long_contracts=long_value,
            long_percent=_percent(long_pct_raw, "long_percent"),
            short_contracts=short_value,
            short_percent=_percent(short_pct_raw, "short_percent"),
            open_interest=current_oi if current_oi is not None else 0,
        )
        if item.long_contracts > item.open_interest or item.short_contracts > item.open_interest:
            raise BPRImportError("position_exceeds_open_interest")
        group[bank_type] = item
        positions[(item.commodity, item.report_date, item.bank_type)] = item

    if current_commodity or group:
        raise BPRImportError("market_group_missing_total_row")
    ordered = tuple(sorted(positions.values(), key=lambda x: (x.commodity, x.bank_type)))
    return BPRImportReport(
        source_id=SOURCE_ID,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        imported_at_utc=imported,
        report_date=as_of,
        row_count=len(parsed_rows),
        snapshot_count=len(ordered),
        positions=ordered,
    )

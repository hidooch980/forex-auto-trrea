"""Read-only importer for the five-column MGX MT5 local audit CSV."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
import hashlib
import io
from pathlib import Path
import re


AUDIT_HEADER = ("time_server", "symbol", "magic", "event", "details")
SYMBOL_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
UINT_RE = re.compile(r"(?:0|[1-9][0-9]*)")
EVENT_RE = re.compile(r"[A-Z][A-Z0-9_]{0,95}")
SERVER_TIME_FORMAT = "%Y.%m.%d %H:%M:%S"


@dataclass(frozen=True)
class Mt5AuditEvent:
    time_server: str
    symbol: str
    magic_number: int
    event: str
    details: str


@dataclass(frozen=True)
class Mt5AuditLogResult:
    events: tuple[Mt5AuditEvent, ...]
    raw_sha256: str
    status: str
    encoding: str
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def audit_mt5_audit_log_csv(
    path: str | Path,
    *,
    expected_magic_number: int | None = None,
    expected_symbol: str | None = None,
    expected_timeframe: str | None = None,
    encoding: str = "cp1252",
    max_bytes: int = 5_000_000,
    max_rows: int = 100_000,
) -> Mt5AuditLogResult:
    """Validate the EA's headered 5-column audit log without changing it.

    Server timestamps are retained verbatim; they are not converted to UTC.
    FILE_ANSI depends on the Windows code page, so encoding is explicit.
    """
    if not isinstance(encoding, str) or not encoding or not encoding.isascii():
        raise ValueError("encoding_must_be_nonempty_ascii_name")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 5_000_000:
        raise ValueError("max_bytes_must_be_between_1_and_5000000")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 100_000:
        raise ValueError("max_rows_must_be_between_1_and_100000")
    if expected_magic_number is not None and (
        isinstance(expected_magic_number, bool) or not isinstance(expected_magic_number, int)
        or expected_magic_number < 0
    ):
        raise ValueError("expected_magic_number_must_be_nonnegative_integer")
    if expected_symbol is not None and (
        not isinstance(expected_symbol, str) or not SYMBOL_RE.fullmatch(expected_symbol)
    ):
        raise ValueError("expected_symbol_invalid")
    if expected_timeframe is not None and (
        not isinstance(expected_timeframe, str)
        or not re.fullmatch(r"PERIOD_[A-Z0-9]+", expected_timeframe)
    ):
        raise ValueError("expected_timeframe_invalid")

    source = Path(path)
    raw = source.read_bytes()
    if not raw:
        raise ValueError("mt5_audit_log_empty_file")
    if len(raw) > max_bytes:
        raise ValueError("mt5_audit_log_exceeds_size_limit")
    try:
        text = raw.decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        raise ValueError("mt5_audit_log_encoding_invalid") from exc

    if expected_magic_number is not None and expected_symbol is not None and expected_timeframe is not None:
        expected_name = f"MGX_Audit_{expected_magic_number}_{expected_symbol}_{expected_timeframe}.csv"
        if source.name != expected_name:
            raise ValueError("mt5_audit_log_filename_identity_mismatch")

    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=",", strict=True))
    except csv.Error as exc:
        raise ValueError("mt5_audit_log_csv_malformed") from exc
    if not rows or tuple(rows[0]) != AUDIT_HEADER:
        raise ValueError("mt5_audit_log_header_mismatch")
    if len(rows) - 1 > max_rows:
        raise ValueError("mt5_audit_log_exceeds_row_limit")

    events: list[Mt5AuditEvent] = []
    for row_number, row in enumerate(rows[1:], start=2):
        if len(row) != 5:
            raise ValueError(f"mt5_audit_log_field_count_mismatch_row_{row_number}")
        time_server, symbol, magic_text, event, details = row
        try:
            datetime.strptime(time_server, SERVER_TIME_FORMAT)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"mt5_audit_log_server_time_invalid_row_{row_number}") from exc
        if not SYMBOL_RE.fullmatch(symbol):
            raise ValueError(f"mt5_audit_log_symbol_invalid_row_{row_number}")
        if not UINT_RE.fullmatch(magic_text):
            raise ValueError(f"mt5_audit_log_magic_invalid_row_{row_number}")
        magic_number = int(magic_text)
        if not EVENT_RE.fullmatch(event):
            raise ValueError(f"mt5_audit_log_event_invalid_row_{row_number}")
        if expected_magic_number is not None and magic_number != expected_magic_number:
            raise ValueError(f"mt5_audit_log_magic_mismatch_row_{row_number}")
        if expected_symbol is not None and symbol != expected_symbol:
            raise ValueError(f"mt5_audit_log_symbol_mismatch_row_{row_number}")
        events.append(Mt5AuditEvent(time_server, symbol, magic_number, event, details))

    return Mt5AuditLogResult(
        events=tuple(events),
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        status="VALID_EMPTY_AUDIT_LOG" if not events else "VALID_READ_ONLY_AUDIT",
        encoding=encoding,
    )

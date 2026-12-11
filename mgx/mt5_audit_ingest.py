"""Read-only validator and Phase 3 evidence importer for the MT5 audit CSV.

The legacy EA audit file has a header and five columns but no row sequence,
hash chain, account login, or cryptographic terminal attestation. Imported
records therefore remain unverified audit evidence only.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re


EXPECTED_HEADER = ("time_server", "symbol", "magic", "event", "details")
TIME_RE = re.compile(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
SYMBOL_RE = re.compile(r"[A-Za-z0-9._-]+")
MAGIC_RE = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class AuditCsvResult:
    rows_seen: int
    symbol: str
    magic: int
    raw_sha256: str
    status: str
    raw_rows: tuple[dict[str, str], ...] = ()
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def audit_mt5_audit_csv(
    path: str | Path,
    *,
    expected_symbol: str | None = None,
    expected_magic: int | None = None,
    encoding: str = "utf-8-sig",
    max_rows: int = 100_000,
    max_bytes: int = 32 * 1024 * 1024,
) -> AuditCsvResult:
    """Validate one complete headered MT5 audit log without assigning UTC."""
    if not isinstance(encoding, str) or not encoding.strip():
        raise ValueError("encoding_must_be_explicit_nonempty_text")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 100_000:
        raise ValueError("max_rows_must_be_between_1_and_100000")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 32 * 1024 * 1024:
        raise ValueError("max_bytes_must_be_between_1_and_32mb")

    raw = Path(path).read_bytes()
    if not raw:
        raise ValueError("audit_csv_is_empty")
    if len(raw) > max_bytes:
        raise ValueError("audit_csv_max_bytes_exceeded")
    try:
        text = raw.decode(encoding)
    except (UnicodeError, LookupError) as exc:
        raise ValueError("audit_csv_encoding_invalid_or_mismatched") from exc

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
    except StopIteration as exc:
        raise ValueError("audit_csv_header_missing") from exc
    if tuple(header) != EXPECTED_HEADER:
        raise ValueError("audit_csv_header_mismatch")

    rows: list[dict[str, str]] = []
    identity: tuple[str, str] | None = None
    for line, values in enumerate(reader, start=2):
        if line - 1 > max_rows:
            raise ValueError("audit_csv_max_rows_exceeded")
        if len(values) != len(EXPECTED_HEADER):
            raise ValueError(f"line_{line}_row_width_invalid")
        row = dict(zip(EXPECTED_HEADER, values))
        if not TIME_RE.fullmatch(row["time_server"]):
            raise ValueError(f"line_{line}_time_server_format_invalid")
        try:
            datetime.strptime(row["time_server"], "%Y.%m.%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"line_{line}_time_server_date_invalid") from exc
        if not row["symbol"].isascii() or not SYMBOL_RE.fullmatch(row["symbol"]):
            raise ValueError(f"line_{line}_symbol_invalid")
        if not row["magic"].isascii() or not MAGIC_RE.fullmatch(row["magic"]):
            raise ValueError(f"line_{line}_magic_invalid")
        current = (row["symbol"], row["magic"])
        if identity is None:
            identity = current
        elif identity != current:
            raise ValueError(f"line_{line}_journal_identity_changed")
        rows.append(row)

    if not rows or identity is None:
        raise ValueError("audit_csv_contains_no_events")
    symbol, magic_text = identity
    if expected_symbol is not None and expected_symbol != symbol:
        raise ValueError("audit_csv_symbol_does_not_match_expected")
    if expected_magic is not None:
        if isinstance(expected_magic, bool) or not isinstance(expected_magic, int) or expected_magic < 0:
            raise ValueError("expected_magic_must_be_nonnegative_integer")
        if str(expected_magic) != magic_text:
            raise ValueError("audit_csv_magic_does_not_match_expected")

    return AuditCsvResult(
        rows_seen=len(rows),
        symbol=symbol,
        magic=int(magic_text),
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        status="VALID_UNVERIFIED_AUDIT_LOG",
        raw_rows=tuple(rows),
    )


def record_mt5_audit_csv(
    journal: "Phase3Journal",
    path: str | Path,
    *,
    actor_ref: str,
    source_instance_ref: str,
    imported_at_utc: str,
    expected_symbol: str | None = None,
    expected_magic: int | None = None,
    encoding: str = "utf-8-sig",
) -> tuple["StoredEvent", ...]:
    """Append validated audit rows to Phase 3; never promote them to signals.

    source_instance_ref is an operator-supplied scope label, not an authenticated
    account or terminal identity. Stable line-number identities make exact
    retries idempotent and changed historical rows explicit conflicts.
    """
    from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal, StoredEvent

    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")
    if (
        not isinstance(source_instance_ref, str)
        or not source_instance_ref.strip()
        or len(source_instance_ref) > 200
        or not source_instance_ref.isascii()
        or "|" in source_instance_ref
    ):
        raise ValueError("source_instance_ref_must_be_nonempty_ascii_scope_label")
    if not journal.verify():
        raise ValueError("phase3_journal_chain_invalid")

    audit = audit_mt5_audit_csv(
        path, expected_symbol=expected_symbol,
        expected_magic=expected_magic, encoding=encoding,
    )
    scope = hashlib.sha256(json.dumps(
        [source_instance_ref.strip(), audit.symbol, str(audit.magic)],
        separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    subject_id = "mt5-audit-" + scope
    stored: list[StoredEvent] = []

    for line_number, row in enumerate(audit.raw_rows, start=2):
        row_hash = hashlib.sha256(json.dumps(
            row, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        event_id = f"{subject_id}-{line_number}"
        idempotency_key = f"mt5-audit:{scope}:{line_number}"
        payload = {
            "schema_version": "1",
            "artifact_type": "mt5_ea_audit_csv_row",
            "disposition": "AUDIT_EVIDENCE_ONLY",
            "evidence_status": "UNVERIFIED_LOCAL_AUDIT_LOG",
            "source": "MT5_LOCAL_AUDIT_CSV",
            "source_instance_ref": source_instance_ref.strip(),
            "symbol": audit.symbol,
            "magic": audit.magic,
            "line_number": line_number,
            "row_sha256": row_hash,
            "time_server": row["time_server"],
            "time_basis": "BROKER_SERVER_LOCAL_WALL_TIME",
            "event": row["event"],
            "details": row["details"],
            "gfimac_ingestion": False,
            "mieds_eligible": False,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
            "limitations": [
                "Legacy audit CSV has no row sequence or source-provided hash chain.",
                "The row has no account login or cryptographic terminal attestation.",
                "Source instance label is operator-supplied and is not authenticated.",
                "Broker-server wall time is not UTC and has no verified offset here.",
                "Audit details are untrusted text and cannot authorize an order.",
            ],
        }
        existing = journal.get_event(event_id)
        if existing is not None:
            if (
                existing.event_type == "research_artifact"
                and existing.subject_id == subject_id
                and existing.actor_ref == actor_ref.strip()
                and existing.payload == payload
            ):
                stored.append(existing)
                continue
            raise IdempotencyConflict(
                "MT5 audit line already exists with different evidence or attribution"
            )
        try:
            event = journal.append(
                event_id=event_id, event_type="research_artifact",
                subject_id=subject_id, actor_ref=actor_ref.strip(),
                recorded_at_utc=imported_at_utc,
                idempotency_key=idempotency_key, payload=payload,
            )
        except IdempotencyConflict:
            raced = journal.get_event(event_id)
            if (
                raced is not None
                and raced.event_type == "research_artifact"
                and raced.subject_id == subject_id
                and raced.actor_ref == actor_ref.strip()
                and raced.payload == payload
            ):
                event = raced
            else:
                raise
        stored.append(event)

    return tuple(stored)

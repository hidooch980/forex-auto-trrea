"""Read-only validator and Phase 3 evidence importer for MT5 deal evidence CSV.

The EA writes 13 headerless ANSI CSV fields and a SHA-256 hash chain. The
importer verifies file integrity and stable labels; it does not authenticate
the terminal, establish broker truth, or prove that a position is closed.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re


EXPECTED_FIELDS = (
    "sequence", "deal_ticket", "order_ticket", "position_identifier",
    "entry_type", "volume", "symbol", "magic_number", "deal_comment",
    "intent_id", "time_server_epoch", "previous_hash", "record_hash",
)
UINT_RE = re.compile(r"(?:0|[1-9][0-9]*)")
POSITIVE_UINT_RE = re.compile(r"[1-9][0-9]*")
VOLUME_RE = re.compile(r"(?:0|[1-9][0-9]*)\.[0-9]{8}")
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,255}")
SYMBOL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
HASH_RE = re.compile(r"[0-9A-F]{64}")


@dataclass(frozen=True)
class DealEvidenceImportResult:
    rows_seen: int
    account_login: str
    symbol: str
    magic_number: int
    head_hash: str
    raw_sha256: str
    unique_deal_tickets: int
    status: str
    raw_rows: tuple[dict[str, str], ...] = ()
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def audit_mt5_deal_evidence_csv(
    path: str | Path,
    *,
    expected_account_login: str,
    expected_magic_number: int,
    expected_symbol: str | None = None,
    encoding: str = "cp1252",
    max_rows: int = 100_000,
    max_bytes: int = 32 * 1024 * 1024,
) -> DealEvidenceImportResult:
    """Validate all rows and the SHA-256 chain before returning evidence."""
    if not isinstance(expected_account_login, str) or not POSITIVE_UINT_RE.fullmatch(expected_account_login):
        raise ValueError("expected_account_login_must_be_positive_decimal_text")
    if isinstance(expected_magic_number, bool) or not isinstance(expected_magic_number, int) or expected_magic_number < 0:
        raise ValueError("expected_magic_number_must_be_nonnegative_integer")
    if not isinstance(encoding, str) or not encoding.strip():
        raise ValueError("encoding_must_be_explicit_nonempty_text")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 100_000:
        raise ValueError("max_rows_must_be_between_1_and_100000")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 32 * 1024 * 1024:
        raise ValueError("max_bytes_must_be_between_1_and_32mb")

    raw = Path(path).read_bytes()
    if not raw:
        raise ValueError("deal_evidence_file_is_empty")
    if len(raw) > max_bytes:
        raise ValueError("deal_evidence_max_bytes_exceeded")
    try:
        text = raw.decode(encoding)
    except (UnicodeError, LookupError) as exc:
        raise ValueError("deal_evidence_encoding_invalid_or_mismatched") from exc

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=",", strict=True)
    rows: list[dict[str, str]] = []
    previous_hash = "GENESIS"
    seen_deals: set[str] = set()
    identity: tuple[str, str] | None = None

    for line, values in enumerate(reader, start=1):
        if line > max_rows:
            raise ValueError("deal_evidence_max_rows_exceeded")
        if len(values) != len(EXPECTED_FIELDS):
            raise ValueError(f"line_{line}_field_count_invalid")
        row = dict(zip(EXPECTED_FIELDS, values))
        for field in ("sequence", "deal_ticket", "order_ticket", "position_identifier",
                      "entry_type", "magic_number", "time_server_epoch"):
            if not row[field].isascii() or not UINT_RE.fullmatch(row[field]):
                raise ValueError(f"line_{line}_{field}_format_invalid")
        sequence = int(row["sequence"])
        if sequence != line:
            raise ValueError(f"line_{line}_sequence_not_contiguous")
        for field in ("deal_ticket", "order_ticket", "position_identifier", "time_server_epoch"):
            if int(row[field]) <= 0:
                raise ValueError(f"line_{line}_{field}_must_be_positive")
        if int(row["entry_type"]) not in {0, 1, 2, 3}:
            raise ValueError(f"line_{line}_entry_type_unsupported")
        if int(row["magic_number"]) != expected_magic_number:
            raise ValueError(f"line_{line}_magic_number_mismatch")
        if not row["symbol"].isascii() or not SYMBOL_RE.fullmatch(row["symbol"]):
            raise ValueError(f"line_{line}_symbol_invalid")
        current_identity = (row["symbol"], row["magic_number"])
        if identity is None:
            identity = current_identity
        elif identity != current_identity:
            raise ValueError(f"line_{line}_journal_identity_changed")

        if not VOLUME_RE.fullmatch(row["volume"]):
            raise ValueError(f"line_{line}_volume_format_invalid")
        try:
            volume = Decimal(row["volume"])
        except InvalidOperation as exc:
            raise ValueError(f"line_{line}_volume_invalid") from exc
        if not volume.is_finite() or volume <= 0:
            raise ValueError(f"line_{line}_volume_must_be_positive")

        if row["intent_id"] and (
            not row["intent_id"].isascii() or not TOKEN_RE.fullmatch(row["intent_id"])
        ):
            raise ValueError(f"line_{line}_intent_id_invalid")
        if len(row["deal_comment"]) > 2048:
            raise ValueError(f"line_{line}_deal_comment_too_long")
        if row["previous_hash"] != previous_hash:
            raise ValueError(f"line_{line}_previous_hash_mismatch")
        if not HASH_RE.fullmatch(row["record_hash"]):
            raise ValueError(f"line_{line}_record_hash_format_invalid")
        payload = "|".join(row[field] for field in EXPECTED_FIELDS[:-1])
        calculated = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
        if calculated != row["record_hash"]:
            raise ValueError(f"line_{line}_record_hash_mismatch")

        if row["deal_ticket"] in seen_deals:
            raise ValueError(f"line_{line}_duplicate_deal_ticket")
        seen_deals.add(row["deal_ticket"])
        previous_hash = row["record_hash"]
        rows.append(row)

    if not rows or identity is None:
        raise ValueError("deal_evidence_contains_no_rows")
    symbol, _magic = identity
    if expected_symbol is not None and expected_symbol != symbol:
        raise ValueError("deal_evidence_symbol_mismatch")

    return DealEvidenceImportResult(
        rows_seen=len(rows),
        account_login=expected_account_login,
        symbol=symbol,
        magic_number=expected_magic_number,
        head_hash=previous_hash,
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        unique_deal_tickets=len(seen_deals),
        status="VALID_HASH_CHAIN_SOURCE_UNVERIFIED",
        raw_rows=tuple(rows),
    )


def record_mt5_deal_evidence_csv(
    journal: "Phase3Journal",
    path: str | Path,
    *,
    actor_ref: str,
    source_instance_ref: str,
    imported_at_utc: str,
    expected_account_login: str,
    expected_magic_number: int,
    expected_symbol: str | None = None,
    encoding: str = "cp1252",
) -> tuple["StoredEvent", ...]:
    """Append validated rows as audit-only Phase 3 evidence; no trade authority."""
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

    audit = audit_mt5_deal_evidence_csv(
        path,
        expected_account_login=expected_account_login,
        expected_magic_number=expected_magic_number,
        expected_symbol=expected_symbol,
        encoding=encoding,
    )
    identity = [
        audit.account_login, audit.symbol, str(audit.magic_number),
        source_instance_ref.strip(),
    ]
    scope = hashlib.sha256(json.dumps(
        identity, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    subject_id = "mt5-deal-evidence-" + scope
    stored: list[StoredEvent] = []

    for line_number, row in enumerate(audit.raw_rows, start=1):
        row_hash = hashlib.sha256(json.dumps(
            row, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        sequence = int(row["sequence"])
        event_id = f"{subject_id}-{sequence}"
        idempotency_key = f"mt5-deal-evidence:{scope}:{sequence}"
        payload = {
            "schema_version": "1",
            "artifact_type": "mt5_deal_evidence_csv_row",
            "disposition": "AUDIT_EVIDENCE_ONLY",
            "evidence_status": "VALID_HASH_CHAIN_SOURCE_UNVERIFIED",
            "source": "MT5_LOCAL_DEAL_EVIDENCE_CSV",
            "source_instance_ref": source_instance_ref.strip(),
            "identity": {
                "account_login": audit.account_login,
                "symbol": audit.symbol,
                "magic_number": audit.magic_number,
            },
            "sequence": sequence,
            "deal_ticket": int(row["deal_ticket"]),
            "order_ticket": int(row["order_ticket"]),
            "position_identifier": int(row["position_identifier"]),
            "entry_type": int(row["entry_type"]),
            "volume": row["volume"],
            "deal_comment": row["deal_comment"],
            "intent_id": row["intent_id"],
            "time_server_epoch": int(row["time_server_epoch"]),
            "time_basis": "BROKER_SERVER_EPOCH_NOT_UTC",
            "previous_hash": row["previous_hash"],
            "record_hash": row["record_hash"],
            "row_sha256": row_hash,
            "gfimac_ingestion": False,
            "mieds_eligible": False,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
            "limitations": [
                "Hash chain proves internal continuity, not broker or terminal authenticity.",
                "Account login and source instance are operator-supplied labels, not authenticated.",
                "Broker-server epoch is not converted to UTC.",
                "Deal evidence alone does not prove a position is closed or reconcile account history.",
                "DEAL_ENTRY_INOUT remains an ambiguous reversal requiring independent review.",
                "This evidence cannot create, amend, close or release an order or risk lock.",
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
                "MT5 deal evidence sequence already exists with different content or attribution"
            )
        try:
            event = journal.append(
                event_id=event_id,
                event_type="research_artifact",
                subject_id=subject_id,
                actor_ref=actor_ref.strip(),
                recorded_at_utc=imported_at_utc,
                idempotency_key=idempotency_key,
                payload=payload,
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

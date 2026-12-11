"""Read-only validator for the MT5 order-lifecycle CSV journal.

The importer verifies the EA's 20-column, headerless CSV contract and SHA-256
chain. It does not submit orders, reconcile with a broker, or authorize trading.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any


EXPECTED_FIELDS = (
    "sequence", "intent_id", "event", "account_login", "server", "symbol",
    "timeframe", "signal_bar_server_epoch", "magic_number", "requested_volume",
    "filled_volume", "stop_loss", "take_profit", "order_ticket", "deal_ticket",
    "retcode", "correlation", "time_server_epoch", "previous_hash", "record_hash",
)
GENESIS = "GENESIS"
HASH_RE = re.compile(r"[A-F0-9]{64}")
UINT_RE = re.compile(r"(?:0|[1-9][0-9]*)")
POSITIVE_UINT_RE = re.compile(r"[1-9][0-9]*")
DECIMAL_RE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")

TRANSITIONS = {
    "INTENT_RECORDED": {"ACCEPTED_WORKING", "PARTIALLY_FILLED", "FILLED",
        "REJECTED_FINAL", "SUBMISSION_UNKNOWN", "RECONCILIATION_MATCHED",
        "CONFLICT", "LOCKED_CORRUPT"},
    "ACCEPTED_WORKING": {"PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING",
        "SUBMISSION_UNKNOWN", "CONFLICT", "RECONCILIATION_MATCHED", "LOCKED_CORRUPT"},
    "PARTIALLY_FILLED": {"PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING",
        "CANCELLED_PARTIAL", "SUBMISSION_UNKNOWN", "CONFLICT",
        "RECONCILIATION_MATCHED", "LOCKED_CORRUPT"},
    "CANCEL_PENDING": {"CANCELLED_ZERO", "CANCELLED_PARTIAL", "PARTIALLY_FILLED",
        "FILLED", "SUBMISSION_UNKNOWN", "CONFLICT", "RECONCILIATION_MATCHED",
        "LOCKED_CORRUPT"},
    "SUBMISSION_UNKNOWN": {"RECONCILIATION_MATCHED", "REJECTED_FINAL",
        "CONFLICT", "LOCKED_CORRUPT"},
    "RECONCILIATION_MATCHED": {"CLOSED", "CONFLICT", "LOCKED_CORRUPT"},
    "FILLED": {"CLOSED", "CONFLICT", "LOCKED_CORRUPT"},
    "CANCELLED_PARTIAL": {"CANCELLED_PARTIAL", "FILLED", "CLOSED",
        "CONFLICT", "LOCKED_CORRUPT"},
    "CONFLICT": {"LOCKED_CORRUPT"},
    "LOCKED_CORRUPT": set(),
    "REJECTED_FINAL": set(),
    "CANCELLED_ZERO": set(),
    "CLOSED": set(),
}
READ_ONLY_EVENTS = {
    "RECONCILIATION_NO_MATCH",
    "RECONCILIATION_HISTORY_UNAVAILABLE",
}
TERMINAL_STATES = {"REJECTED_FINAL", "CANCELLED_ZERO", "CLOSED"}


@dataclass(frozen=True)
class LifecycleImportResult:
    rows_seen: int
    intents_seen: int
    unresolved_intents: tuple[str, ...]
    final_states: dict[str, str]
    account_login: str
    server: str
    symbol: str
    timeframe: str
    magic_number: int
    head_hash: str
    status: str
    raw_rows: tuple[dict[str, str], ...] = ()
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def _positive_decimal(value: str, field: str, line: int, *, allow_zero: bool = False) -> Decimal:
    if not DECIMAL_RE.fullmatch(value):
        raise ValueError(f"line_{line}_{field}_format_invalid")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"line_{line}_{field}_format_invalid") from exc
    if not number.is_finite() or (number < 0 if allow_zero else number <= 0):
        raise ValueError(f"line_{line}_{field}_range_invalid")
    return number


def _uint(value: str, field: str, line: int, *, positive: bool = False) -> int:
    pattern = POSITIVE_UINT_RE if positive else UINT_RE
    if not pattern.fullmatch(value):
        raise ValueError(f"line_{line}_{field}_format_invalid")
    return int(value)


def _row_hash(row: dict[str, str]) -> str:
    payload = "|".join(row[field] for field in EXPECTED_FIELDS[:-1])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def audit_mt5_order_lifecycle_csv(
    path: str | Path,
    *,
    expected_account_login: str | None = None,
    expected_server: str | None = None,
    expected_symbol: str | None = None,
    expected_timeframe: str | None = None,
    expected_magic_number: int | None = None,
    include_raw_rows: bool = False,
    max_rows: int = 100_000,
) -> LifecycleImportResult:
    """Verify one account/symbol/timeframe/Magic-scoped headerless EA journal.

    All rows are validated before a result is returned. A malformed row,
    identity change, illegal transition, sequence gap or hash mismatch rejects
    the complete file; no partial import is exposed.
    """
    if not isinstance(include_raw_rows, bool):
        raise ValueError("include_raw_rows_must_be_boolean")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= 100_000:
        raise ValueError("max_rows_must_be_between_1_and_100000")
    states: dict[str, str] = {}
    raw_rows: list[dict[str, str]] = []
    last_filled: dict[str, Decimal] = {}
    immutable: dict[str, tuple[str, str, str, str, str, str, str]] = {}
    previous_hash = GENESIS
    identity: tuple[str, str, str, str, str] | None = None
    rows_seen = 0

    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        for line, values in enumerate(reader, start=1):
            if line > max_rows:
                raise ValueError("lifecycle_csv_max_rows_exceeded")
            if len(values) != len(EXPECTED_FIELDS):
                raise ValueError(f"line_{line}_row_width_invalid")
            row = dict(zip(EXPECTED_FIELDS, values))
            if any(value == "" for key, value in row.items()
                   if key not in {"order_ticket", "deal_ticket"}):
                raise ValueError(f"line_{line}_required_field_empty")
            seq = _uint(row["sequence"], "sequence", line, positive=True)
            if seq != line:
                raise ValueError(f"line_{line}_sequence_gap")
            if not row["intent_id"].isascii() or not re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", row["intent_id"]):
                raise ValueError(f"line_{line}_intent_id_invalid")
            if not row["correlation"].isascii() or not re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", row["correlation"]):
                raise ValueError(f"line_{line}_correlation_invalid")
            if not row["account_login"].isascii() or not re.fullmatch(r"[0-9]{1,20}", row["account_login"]):
                raise ValueError(f"line_{line}_account_login_invalid")
            if not row["server"].isascii() or not re.fullmatch(r"[A-Za-z0-9][ -~]{0,127}", row["server"]) or "|" in row["server"]:
                raise ValueError(f"line_{line}_server_invalid")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", row["symbol"]):
                raise ValueError(f"line_{line}_symbol_invalid")
            if not re.fullmatch(r"PERIOD_[A-Z0-9]+", row["timeframe"]):
                raise ValueError(f"line_{line}_timeframe_invalid")
            signal_bar = _uint(row["signal_bar_server_epoch"], "signal_bar_server_epoch", line, positive=True)
            magic = _uint(row["magic_number"], "magic_number", line)
            _uint(row["time_server_epoch"], "time_server_epoch", line, positive=True)
            _uint(row["retcode"], "retcode", line)
            for field in ("order_ticket", "deal_ticket"):
                if row[field] != "":
                    _uint(row[field], field, line)
            requested = _positive_decimal(row["requested_volume"], "requested_volume", line)
            filled = _positive_decimal(row["filled_volume"], "filled_volume", line, allow_zero=True)
            _positive_decimal(row["stop_loss"], "stop_loss", line)
            _positive_decimal(row["take_profit"], "take_profit", line)
            if filled > requested + Decimal("0.00000001"):
                raise ValueError(f"line_{line}_filled_volume_exceeds_requested")
            if row["previous_hash"] != previous_hash:
                raise ValueError(f"line_{line}_previous_hash_mismatch")
            if not HASH_RE.fullmatch(row["record_hash"]):
                raise ValueError(f"line_{line}_record_hash_format_invalid")
            if _row_hash(row) != row["record_hash"]:
                raise ValueError(f"line_{line}_record_hash_mismatch")

            current_identity = (
                row["account_login"], row["server"], row["symbol"],
                row["timeframe"], row["magic_number"],
            )
            if identity is None:
                identity = current_identity
            elif current_identity != identity:
                raise ValueError(f"line_{line}_journal_identity_changed")

            intent_id, event = row["intent_id"], row["event"]
            if event == "INTENT_RECORDED":
                if intent_id in states:
                    raise ValueError(f"line_{line}_duplicate_intent_id")
                if filled != 0:
                    raise ValueError(f"line_{line}_initial_filled_volume_not_zero")
                states[intent_id] = event
                last_filled[intent_id] = filled
                immutable[intent_id] = (
                    row["correlation"], row["signal_bar_server_epoch"],
                    row["requested_volume"], row["stop_loss"],
                    row["take_profit"], row["symbol"], row["magic_number"],
                )
            elif event in READ_ONLY_EVENTS:
                if intent_id not in states:
                    raise ValueError(f"line_{line}_evidence_unknown_intent")
                expected_immutable = immutable[intent_id]
                actual_immutable = (
                    row["correlation"], row["signal_bar_server_epoch"],
                    row["requested_volume"], row["stop_loss"],
                    row["take_profit"], row["symbol"], row["magic_number"],
                )
                if actual_immutable != expected_immutable:
                    raise ValueError(f"line_{line}_intent_fields_changed")
                if filled != last_filled[intent_id]:
                    raise ValueError(f"line_{line}_evidence_filled_volume_changed")
            else:
                if intent_id not in states:
                    raise ValueError(f"line_{line}_transition_unknown_intent")
                if event not in TRANSITIONS[states[intent_id]]:
                    raise ValueError(f"line_{line}_illegal_transition")
                expected_immutable = immutable[intent_id]
                actual_immutable = (
                    row["correlation"], row["signal_bar_server_epoch"],
                    row["requested_volume"], row["stop_loss"],
                    row["take_profit"], row["symbol"], row["magic_number"],
                )
                if actual_immutable != expected_immutable:
                    raise ValueError(f"line_{line}_intent_fields_changed")
                if filled < last_filled[intent_id]:
                    raise ValueError(f"line_{line}_filled_volume_decreased")
                if event not in {"PARTIALLY_FILLED", "CANCELLED_PARTIAL", "FILLED"} and filled != last_filled[intent_id]:
                    raise ValueError(f"line_{line}_non_fill_event_changed_filled_volume")
                if event in {"PARTIALLY_FILLED", "CANCELLED_PARTIAL", "FILLED"} and filled <= 0:
                    raise ValueError(f"line_{line}_fill_event_without_volume")
                states[intent_id] = event
                last_filled[intent_id] = filled

            previous_hash = row["record_hash"]
            if include_raw_rows:
                raw_rows.append(dict(row))
            rows_seen += 1

    if rows_seen == 0 or identity is None:
        raise ValueError("lifecycle_csv_contains_no_events")
    account, server, symbol, timeframe, magic_text = identity
    checks = (
        (expected_account_login, account, "account_login"),
        (expected_server, server, "server"),
        (expected_symbol, symbol, "symbol"),
        (expected_timeframe, timeframe, "timeframe"),
        (str(expected_magic_number) if expected_magic_number is not None else None,
         magic_text, "magic_number"),
    )
    for expected, actual, name in checks:
        if expected is not None and str(expected) != actual:
            raise ValueError(f"journal_{name}_does_not_match_expected")

    unresolved = tuple(sorted(intent_id for intent_id, state in states.items()
                              if state not in TERMINAL_STATES))
    return LifecycleImportResult(
        rows_seen=rows_seen,
        intents_seen=len(states),
        unresolved_intents=unresolved,
        final_states=dict(sorted(states.items())),
        account_login=account,
        server=server,
        symbol=symbol,
        timeframe=timeframe,
        magic_number=int(magic_text),
        head_hash=previous_hash,
        status="VALID_READ_ONLY_AUDIT",
        raw_rows=tuple(raw_rows),
    )



def record_mt5_order_lifecycle_csv(
    journal: "Phase3Journal",
    path: str | Path,
    *,
    actor_ref: str,
    imported_at_utc: str,
    expected_account_login: str | None = None,
    expected_server: str | None = None,
    expected_symbol: str | None = None,
    expected_timeframe: str | None = None,
    expected_magic_number: int | None = None,
) -> tuple["StoredEvent", ...]:
    """Validate the complete EA file, then append each row as audit-only evidence.

    Event identity is scoped to account/server/symbol/timeframe/Magic + sequence.
    Exact re-imports return the original event even when the import timestamp
    differs. A changed row at an existing sequence raises IdempotencyConflict.
    Server epoch values remain explicitly server-time; they are never relabeled UTC.
    """
    from mgx.phase3_runtime import (
        IdempotencyConflict, Phase3Journal, StoredEvent,
    )

    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")
    if not journal.verify():
        raise ValueError("phase3_journal_chain_invalid")

    audit = audit_mt5_order_lifecycle_csv(
        path,
        expected_account_login=expected_account_login,
        expected_server=expected_server,
        expected_symbol=expected_symbol,
        expected_timeframe=expected_timeframe,
        expected_magic_number=expected_magic_number,
        include_raw_rows=True,
    )
    identity_material = [
        audit.account_login, audit.server, audit.symbol,
        audit.timeframe, str(audit.magic_number),
    ]
    identity_digest = hashlib.sha256(json.dumps(
        identity_material, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    subject_id = "mt5-order-lifecycle-" + identity_digest
    stored: list[StoredEvent] = []

    for row in audit.raw_rows:
        sequence = int(row["sequence"])
        event_id = f"{subject_id}-{sequence}"
        idempotency_key = f"mt5-order-lifecycle:{identity_digest}:{sequence}"
        payload = {
            "schema_version": "1",
            "artifact_type": "mt5_order_lifecycle_csv_row",
            "disposition": "AUDIT_EVIDENCE_ONLY",
            "evidence_status": "UNVERIFIED_LOCAL_EXPORT",
            "source": "MT5_LOCAL_ORDER_LIFECYCLE_CSV",
            "identity": {
                "account_login": audit.account_login,
                "server": audit.server,
                "symbol": audit.symbol,
                "timeframe": audit.timeframe,
                "magic_number": audit.magic_number,
            },
            "sequence": sequence,
            "event": row["event"],
            "time_server_epoch": row["time_server_epoch"],
            "time_basis": "BROKER_SERVER_EPOCH_SECONDS",
            "previous_hash": row["previous_hash"],
            "record_hash_sha256": row["record_hash"],
            "raw_fields": {field: row[field] for field in EXPECTED_FIELDS},
            "gfimac_ingestion": False,
            "mieds_eligible": False,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
            "limitations": [
                "Local CSV identity labels are not cryptographic terminal attestation.",
                "Broker-side order/deal reconciliation is not performed by this importer.",
                "Broker-server epoch is not converted to UTC without verified offset evidence.",
                "Source rights and retention policy have not been independently reviewed.",
                "This artifact cannot authorize, submit, modify, or close an order.",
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
                "MT5 lifecycle sequence already exists with different evidence or attribution"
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

"""Read-only cross-check between MT5 Order Lifecycle and Deal Evidence files.

A clean result means the two local exports agree on ticket/intent references.
It does not prove broker truth, account completeness, or position closure.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from mgx.mt5_deal_evidence_ingest import audit_mt5_deal_evidence_csv
from mgx.mt5_order_lifecycle_ingest import audit_mt5_order_lifecycle_csv


@dataclass(frozen=True)
class DealLifecycleReconciliation:
    status: str
    account_login: str
    server: str
    symbol: str
    timeframe: str
    magic_number: int
    lifecycle_rows: int
    deal_rows: int
    matched_deals: tuple[str, ...]
    unmapped_deals: tuple[str, ...]
    missing_lifecycle_intents: tuple[str, ...]
    missing_lifecycle_deal_pairs: tuple[str, ...]
    missing_deal_evidence_pairs: tuple[str, ...]
    ambiguous_inout_deals: tuple[str, ...]
    lifecycle_head_hash: str
    deal_head_hash: str
    lifecycle_file_sha256: str
    deal_file_sha256: str
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def audit_mt5_deal_lifecycle_pair(
    lifecycle_path: str | Path,
    deal_evidence_path: str | Path,
    *,
    expected_account_login: str,
    expected_server: str,
    expected_symbol: str,
    expected_timeframe: str,
    expected_magic_number: int,
    deal_encoding: str = "cp1252",
) -> DealLifecycleReconciliation:
    """Validate both ledgers and compare every nonzero deal/order/intent pair."""
    lifecycle = audit_mt5_order_lifecycle_csv(
        lifecycle_path,
        expected_account_login=expected_account_login,
        expected_server=expected_server,
        expected_symbol=expected_symbol,
        expected_timeframe=expected_timeframe,
        expected_magic_number=expected_magic_number,
        include_raw_rows=True,
    )
    deals = audit_mt5_deal_evidence_csv(
        deal_evidence_path,
        expected_account_login=expected_account_login,
        expected_magic_number=expected_magic_number,
        expected_symbol=expected_symbol,
        encoding=deal_encoding,
    )

    lifecycle_pairs: set[tuple[str, str, str]] = set()
    for row in lifecycle.raw_rows:
        if int(row["deal_ticket"]) > 0:
            lifecycle_pairs.add((
                row["intent_id"], row["deal_ticket"], row["order_ticket"],
            ))
    deal_pairs: set[tuple[str, str, str]] = set()
    for row in deals.raw_rows:
        if row["intent_id"]:
            deal_pairs.add((
                row["intent_id"], row["deal_ticket"], row["order_ticket"],
            ))

    known_intents = set(lifecycle.final_states)
    matched: list[str] = []
    unmapped: list[str] = []
    missing_intents: list[str] = []
    missing_lifecycle_pairs: list[str] = []
    missing_deal_pairs: list[str] = []
    ambiguous: list[str] = []

    for row in deals.raw_rows:
        ticket = row["deal_ticket"]
        intent = row["intent_id"]
        if not intent:
            unmapped.append(ticket)
            continue
        if intent not in known_intents:
            missing_intents.append(ticket)
        pair = (intent, ticket, row["order_ticket"])
        if pair not in lifecycle_pairs:
            missing_lifecycle_pairs.append(ticket)
        if row["entry_type"] == "2":
            ambiguous.append(ticket)
        if intent in known_intents and pair in lifecycle_pairs and row["entry_type"] != "2":
            matched.append(ticket)

    for intent, deal_ticket, order_ticket in lifecycle_pairs:
        if (intent, deal_ticket, order_ticket) not in deal_pairs:
            missing_deal_pairs.append(deal_ticket)

    reasons = (
        unmapped or missing_intents or missing_lifecycle_pairs
        or missing_deal_pairs or ambiguous
    )
    return DealLifecycleReconciliation(
        status="REVIEW_REQUIRED" if reasons else "CONSISTENT_LOCAL_EVIDENCE",
        account_login=lifecycle.account_login,
        server=lifecycle.server,
        symbol=lifecycle.symbol,
        timeframe=lifecycle.timeframe,
        magic_number=lifecycle.magic_number,
        lifecycle_rows=lifecycle.rows_seen,
        deal_rows=deals.rows_seen,
        matched_deals=tuple(sorted(set(matched), key=int)),
        unmapped_deals=tuple(sorted(set(unmapped), key=int)),
        missing_lifecycle_intents=tuple(sorted(set(missing_intents), key=int)),
        missing_lifecycle_deal_pairs=tuple(sorted(set(missing_lifecycle_pairs), key=int)),
        missing_deal_evidence_pairs=tuple(sorted(set(missing_deal_pairs), key=int)),
        ambiguous_inout_deals=tuple(sorted(set(ambiguous), key=int)),
        lifecycle_head_hash=lifecycle.head_hash,
        deal_head_hash=deals.head_hash,
        lifecycle_file_sha256=hashlib.sha256(Path(lifecycle_path).read_bytes()).hexdigest(),
        deal_file_sha256=deals.raw_sha256,
    )


def record_mt5_deal_lifecycle_reconciliation(
    journal: "Phase3Journal",
    lifecycle_path: str | Path,
    deal_evidence_path: str | Path,
    *,
    actor_ref: str,
    source_instance_ref: str,
    imported_at_utc: str,
    expected_account_login: str,
    expected_server: str,
    expected_symbol: str,
    expected_timeframe: str,
    expected_magic_number: int,
    deal_encoding: str = "cp1252",
) -> "StoredEvent":
    """Persist the cross-check result as non-authoritative audit evidence."""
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

    report = audit_mt5_deal_lifecycle_pair(
        lifecycle_path, deal_evidence_path,
        expected_account_login=expected_account_login,
        expected_server=expected_server,
        expected_symbol=expected_symbol,
        expected_timeframe=expected_timeframe,
        expected_magic_number=expected_magic_number,
        deal_encoding=deal_encoding,
    )
    identity = [
        report.account_login, report.server, report.symbol, report.timeframe,
        str(report.magic_number), source_instance_ref.strip(),
    ]
    scope = hashlib.sha256(json.dumps(
        identity, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    evidence_hash = hashlib.sha256(json.dumps({
        "lifecycle_file_sha256": report.lifecycle_file_sha256,
        "deal_file_sha256": report.deal_file_sha256,
    }, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    subject_id = "mt5-deal-lifecycle-reconcile-" + scope
    event_id = subject_id + "-" + evidence_hash
    idempotency_key = "mt5-deal-lifecycle-reconcile:" + scope + ":" + evidence_hash
    payload = {
        "schema_version": "1",
        "artifact_type": "mt5_deal_lifecycle_cross_audit",
        "disposition": "AUDIT_EVIDENCE_ONLY",
        "evidence_status": report.status,
        "source_instance_ref": source_instance_ref.strip(),
        "identity": {
            "account_login": report.account_login,
            "server": report.server,
            "symbol": report.symbol,
            "timeframe": report.timeframe,
            "magic_number": report.magic_number,
        },
        "counts": {
            "lifecycle_rows": report.lifecycle_rows,
            "deal_rows": report.deal_rows,
            "matched_deals": len(report.matched_deals),
        },
        "matched_deals": list(report.matched_deals),
        "unmapped_deals": list(report.unmapped_deals),
        "missing_lifecycle_intents": list(report.missing_lifecycle_intents),
        "missing_lifecycle_deal_pairs": list(report.missing_lifecycle_deal_pairs),
        "missing_deal_evidence_pairs": list(report.missing_deal_evidence_pairs),
        "ambiguous_inout_deals": list(report.ambiguous_inout_deals),
        "lifecycle_head_hash": report.lifecycle_head_hash,
        "deal_head_hash": report.deal_head_hash,
        "lifecycle_file_sha256": report.lifecycle_file_sha256,
        "deal_file_sha256": report.deal_file_sha256,
        "gfimac_ingestion": False,
        "mieds_eligible": False,
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Agreement between local files is not independent broker reconciliation.",
            "Account and source instance labels are operator-supplied, not authenticated.",
            "Deal and lifecycle server times are not normalized to UTC here.",
            "A consistent pair does not prove that a position is closed.",
            "INOUT reversals and unmapped deals require human review.",
            "This report cannot authorize or perform any trading action.",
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
            return existing
        raise IdempotencyConflict("MT5 deal/lifecycle audit identity conflicts with existing evidence")
    try:
        return journal.append(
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
            return raced
        raise

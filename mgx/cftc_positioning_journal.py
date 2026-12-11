"""Append-only journal boundary for explicitly supplied CFTC positioning rows.

This records validated evidence for audit/replay only. It does not mark CFTC
connected, construct a GFIMAC DataRecord, feed MIEDS, infer FX symbols, or
produce a market/trading signal.
"""
from __future__ import annotations

import hashlib
import json

from mgx.cftc_positioning import CFTCPositioningRecord
from mgx.phase3_runtime import Phase3Journal, StoredEvent


def _identity(record: CFTCPositioningRecord) -> str:
    material = "\\x1f".join((
        record.source_id,
        record.dataset_id,
        record.dataset_variant,
        record.market_name,
        record.report_period_date,
    ))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def record_cftc_positioning_evidence(
    journal: Phase3Journal,
    *,
    record: CFTCPositioningRecord,
    actor_ref: str,
) -> StoredEvent:
    """Append one report-market-period row using a deterministic idempotency key.

    Exact retries return the original event. A changed payload for the same
    dataset/market/report-period raises Phase3Journal.IdempotencyConflict,
    preserving corrections as an explicit review task rather than silently
    overwriting historical evidence.
    """
    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(record, CFTCPositioningRecord):
        raise TypeError("record_must_be_cftc_positioning_record")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")

    evidence = record.to_evidence_dict()
    identity = _identity(record)
    idempotency_key = "cftc-positioning:" + identity
    event_id = "cftc-positioning-" + identity
    evidence_hash = hashlib.sha256(json.dumps(
        evidence, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")).hexdigest()

    payload = {
        "schema_version": "1",
        "artifact_type": "cftc_tff_futures_only_positioning_row",
        "disposition": "AUDIT_EVIDENCE_ONLY",
        "evidence_status": "UNVERIFIED",
        "evidence_hash_sha256": evidence_hash,
        "gfimac_ingestion": False,
        "mieds_eligible": False,
        "trade_signal": False,
        "execution_allowed": False,
        "evidence": evidence,
        "governance_limitations": [
            "Source terms and data rights have not been approved.",
            "Provider publication timestamp requires independent verification.",
            "One row is not a complete report or market-wide positioning view.",
            "No futures-to-spot symbol mapping is asserted.",
            "No GFIMAC fusion, MIEDS opportunity assessment, or order action is authorized.",
        ],
    }
    return journal.append(
        event_id=event_id,
        event_type="research_artifact",
        subject_id=event_id,
        actor_ref=actor_ref.strip(),
        recorded_at_utc=record.processed_at_utc,
        idempotency_key=idempotency_key,
        payload=payload,
    )

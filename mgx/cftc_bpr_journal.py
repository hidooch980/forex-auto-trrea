"""Append-only audit journal for monthly CFTC Bank Participation Reports.

Monthly BPR remains distinct from weekly TFF. This boundary stores imported
evidence only; it does not verify publication, grant data rights, map FX symbols,
or authorize market signals or execution.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import re

from mgx.cftc_bpr_import import BPRImportReport, BankPosition, SOURCE_ID
from mgx.phase3_runtime import Phase3Journal, StoredEvent


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _validate_report(report: BPRImportReport) -> None:
    if not isinstance(report, BPRImportReport):
        raise TypeError("report_must_be_bpr_import_report")
    if report.source_id != SOURCE_ID:
        raise ValueError("bpr_source_id_mismatch")
    if report.provenance_status != "UNVERIFIED_IMPORT":
        raise ValueError("bpr_provenance_must_remain_unverified")
    if report.trade_signal != "NO_TRADE" or report.execution_allowed is not False:
        raise ValueError("bpr_import_must_remain_non_trading")
    if not isinstance(report.raw_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", report.raw_sha256):
        raise ValueError("bpr_raw_sha256_invalid")
    try:
        report_day = date.fromisoformat(report.report_date)
        imported = datetime.fromisoformat(report.imported_at_utc.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("bpr_report_date_or_import_timestamp_invalid") from exc
    if imported.tzinfo is None or imported.utcoffset() != timezone.utc.utcoffset(imported):
        raise ValueError("bpr_import_timestamp_must_be_utc")
    if report_day > imported.astimezone(timezone.utc).date():
        raise ValueError("bpr_report_date_after_import_date")
    if isinstance(report.row_count, bool) or not isinstance(report.row_count, int) or report.row_count <= 0:
        raise ValueError("bpr_row_count_must_be_positive")
    if (isinstance(report.snapshot_count, bool) or not isinstance(report.snapshot_count, int)
            or report.snapshot_count != len(report.positions) or report.snapshot_count <= 0):
        raise ValueError("bpr_snapshot_count_mismatch")
    seen: set[tuple[str, str]] = set()
    for item in report.positions:
        if not isinstance(item, BankPosition):
            raise ValueError("bpr_position_type_invalid")
        if item.source_id != SOURCE_ID or item.report_date != report.report_date:
            raise ValueError("bpr_position_provenance_mismatch")
        if not isinstance(item.commodity, str) or not item.commodity.strip():
            raise ValueError("bpr_position_identity_invalid")
        if item.bank_type not in {"US_BANKS", "NON_US_BANKS"}:
            raise ValueError("bpr_position_identity_invalid")
        key = (item.commodity, item.bank_type)
        if key in seen:
            raise ValueError("bpr_duplicate_market_bank_type")
        seen.add(key)
        for value in (item.long_percent, item.short_percent):
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0 or value > 100:
                raise ValueError("bpr_position_percent_invalid")
        for value in (item.long_contracts, item.short_contracts, item.open_interest):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("bpr_position_count_invalid")


def record_cftc_bpr_evidence(
    journal: Phase3Journal, *, report: BPRImportReport, actor_ref: str,
) -> StoredEvent:
    """Append one monthly BPR import; exact retries deduplicate, corrections conflict.

    Identity is source + monthly frequency + report date. A changed import for
    the same month conflicts instead of silently rewriting historical evidence.
    """
    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal_must_be_phase3_journal")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise ValueError("actor_ref_must_be_nonempty_and_at_most_200_chars")
    _validate_report(report)

    positions = []
    for item in report.positions:
        row = asdict(item)
        row["long_percent"] = str(item.long_percent)
        row["short_percent"] = str(item.short_percent)
        positions.append(row)
    evidence = {
        "source_id": report.source_id,
        "report_frequency": "MONTHLY",
        "report_date": report.report_date,
        "imported_at_utc": report.imported_at_utc,
        "raw_sha256": report.raw_sha256,
        "row_count": report.row_count,
        "snapshot_count": report.snapshot_count,
        "provenance_status": report.provenance_status,
        "positions": positions,
        "scope": "CFTC_BANK_AGGREGATES_ONLY",
    }
    evidence_hash = hashlib.sha256(_canonical(evidence)).hexdigest()
    identity = hashlib.sha256(_canonical(
        [report.source_id, "MONTHLY", report.report_date]
    )).hexdigest()
    event_id = "cftc-bpr-monthly-" + identity
    payload = {
        "schema_version": "1",
        "artifact_type": "cftc_bpr_monthly_bank_aggregate_report",
        "report_frequency": "MONTHLY",
        "disposition": "AUDIT_EVIDENCE_ONLY",
        "evidence_status": "UNVERIFIED_IMPORT",
        "evidence_hash_sha256": evidence_hash,
        "gfimac_ingestion": False,
        "mieds_eligible": False,
        "trade_signal": False,
        "execution_allowed": False,
        "evidence": evidence,
        "governance_limitations": [
            "Monthly bank aggregates are not weekly TFF positioning.",
            "Provider publication and retrieval provenance are not independently verified.",
            "Source terms and data rights have not been approved.",
            "Individual bank identities are not present and must not be inferred.",
            "No FX symbol mapping, GFIMAC fusion, MIEDS assessment, or order action is authorized.",
        ],
    }
    return journal.append(
        event_id=event_id, event_type="research_artifact", subject_id=event_id,
        actor_ref=actor_ref.strip(), recorded_at_utc=report.imported_at_utc,
        idempotency_key="cftc-bpr-monthly:" + identity, payload=payload,
    )

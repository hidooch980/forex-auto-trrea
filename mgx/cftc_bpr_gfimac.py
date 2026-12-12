"""Explicitly unverified GFIMAC projection for monthly CFTC BPR imports.

The caller must supply distinct publication, retrieval and processing times.
Import time is never substituted for publication time. Records remain
UNVERIFIED and are not automatically registered, fused, or sent to MIEDS.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json

from mgx.cftc_bpr_import import BPRImportReport, SOURCE_ID
from mgx.gfimac import DataRecord, DataStatus


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(field + "_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def to_gfimac_data_records(
    report: BPRImportReport, *, publication_time_utc: str,
    retrieved_at_utc: str, processed_at_utc: str,
) -> tuple[DataRecord, ...]:
    """Project each commodity aggregate into an unverified GFIMAC DataRecord.

    Publication time is mandatory and must be supplied independently; it is
    never inferred from report_date or imported_at_utc.
    """
    if not isinstance(report, BPRImportReport):
        raise TypeError("report_must_be_bpr_import_report")
    if report.source_id != SOURCE_ID:
        raise ValueError("bpr_source_id_mismatch")
    if report.provenance_status != "UNVERIFIED_IMPORT":
        raise ValueError("bpr_provenance_must_remain_unverified")
    if report.trade_signal != "NO_TRADE" or report.execution_allowed is not False:
        raise ValueError("bpr_import_must_remain_non_trading")
    try:
        report_day = date.fromisoformat(report.report_date)
    except (TypeError, ValueError) as exc:
        raise ValueError("bpr_report_date_invalid") from exc

    published = _utc(publication_time_utc, "publication_time_utc")
    retrieved = _utc(retrieved_at_utc, "retrieved_at_utc")
    processed = _utc(processed_at_utc, "processed_at_utc")
    if published.date() < report_day:
        raise ValueError("publication_time_before_report_date")
    if published > retrieved:
        raise ValueError("publication_after_retrieval")
    if retrieved > processed:
        raise ValueError("retrieval_after_processing")

    grouped: dict[str, list[dict[str, object]]] = {}
    for item in report.positions:
        if item.source_id != SOURCE_ID or item.report_date != report.report_date:
            raise ValueError("bpr_position_provenance_mismatch")
        if item.bank_type not in {"US_BANKS", "NON_US_BANKS"}:
            raise ValueError("bpr_bank_type_invalid")
        grouped.setdefault(item.commodity, []).append({
            "bank_type": item.bank_type,
            "bank_count": item.bank_count,
            "long_contracts": item.long_contracts,
            "long_percent": str(item.long_percent),
            "short_contracts": item.short_contracts,
            "short_percent": str(item.short_percent),
            "open_interest": item.open_interest,
        })

    records = []
    for commodity, positions in sorted(grouped.items()):
        identity = [SOURCE_ID, "MONTHLY", report.report_date, commodity]
        record_id = "cftc-bpr-" + hashlib.sha256(json.dumps(
            identity, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        record = DataRecord(
            record_id=record_id,
            source_id=SOURCE_ID,
            source_version="MONTHLY:BPR",
            symbol=commodity,
            asset_class="FUTURES",
            category="derivatives_positioning",
            event_time_utc=published.isoformat().replace("+00:00", "Z"),
            receive_time_utc=retrieved.isoformat().replace("+00:00", "Z"),
            processing_time_utc=processed.isoformat().replace("+00:00", "Z"),
            timezone_name="UTC",
            value={
                "report_date": report.report_date,
                "report_frequency": "MONTHLY",
                "raw_sha256": report.raw_sha256,
                "positions": sorted(positions, key=lambda row: str(row["bank_type"])),
                "is_live_otc_fx": False,
                "is_complete_market_report": False,
            },
            unit="contracts",
            quality_status=DataStatus.UNVERIFIED,
            confidence_metadata={
                "market_scope": "CFTC_BANK_AGGREGATES_ONLY",
                "publication_time_independently_verified": False,
                "retrieval_provenance_verified": False,
                "rights_reviewed": False,
                "symbol_mapping_applied": False,
            },
            version="1",
            market_scope="CFTC_BANK_AGGREGATES_ONLY",
            rights_basis="UNVERIFIED",
        )
        record.validate()
        records.append(record)
    if not records:
        raise ValueError("bpr_positions_empty")
    return tuple(records)

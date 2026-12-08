"""Persist offline CFTC BPR imports in MGX's append-only research journal.

The monthly report remains REGISTERED_UNVERIFIED until independent source
review. This adapter does not fetch reports, create source-health success,
clear MIEDS, or grant trading authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re

from mgx.cftc_bpr_import import (
    BPRImportReport,
    OFFICIAL_INDEX_URL,
    OFFICIAL_NOTES_URL,
    SOURCE_ID,
)
from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.integrated_store import IntegratedStoreError, MGXIntegratedStore
from mgx.source_health import SourceHealthError

MAX_PERSISTED_POSITIONS = 5_000
SCHEMA_VERSION = "MGX_CFTC_BPR_EVIDENCE_V1"


class BPRPersistenceError(ValueError):
    """Invalid or inconsistent CFTC BPR evidence persistence request."""


@dataclass(frozen=True)
class PersistedBPRImport:
    event_id: str
    event_hash: str
    sequence: int
    source_revision: int
    position_count: int
    source_status: str
    source_health_state: str
    provenance_status: str
    trade_signal: str
    execution_allowed: bool


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise BPRPersistenceError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BPRPersistenceError(field + "_invalid_utc") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise BPRPersistenceError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _source_contract() -> SourceContract:
    return SourceContract(
        source_id=SOURCE_ID,
        provider_name="U.S. Commodity Futures Trading Commission",
        source_type="official_monthly_aggregate_bank_positioning",
        official_url=OFFICIAL_INDEX_URL,
        data_categories=("institutional_positioning",),
        terms_reference=OFFICIAL_NOTES_URL,
        cost_class=CostClass.FREE,
        rate_limit_reference="offline_import_only_no_network_requests",
        coverage=("CFTC_BPR_FUTURES_MONTHLY_US_AND_NON_US_BANK_AGGREGATES",),
        auth_method="none",
        update_cadence_seconds=31 * 24 * 60 * 60,
        status=SourceStatus.REGISTERED_UNVERIFIED,
    )


def persist_cftc_bpr_import(
    store: MGXIntegratedStore,
    report: BPRImportReport,
    *,
    actor_ref: str,
) -> PersistedBPRImport:
    """Append one hash-addressed monthly BPR import without clearing any gate."""
    if not isinstance(store, MGXIntegratedStore):
        raise BPRPersistenceError("store_must_be_MGXIntegratedStore")
    if not isinstance(report, BPRImportReport):
        raise BPRPersistenceError("report_must_be_BPRImportReport")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise BPRPersistenceError("actor_ref_invalid")
    if report.source_id != SOURCE_ID:
        raise BPRPersistenceError("unexpected_cftc_bpr_source_identity")
    if (report.provenance_status != "UNVERIFIED_IMPORT"
            or report.trade_signal != "NO_TRADE"
            or report.execution_allowed is not False):
        raise BPRPersistenceError("unsafe_import_report_state")
    if (not re.fullmatch(r"[a-f0-9]{64}", report.raw_sha256)
            or not report.positions
            or len(report.positions) != report.snapshot_count
            or report.snapshot_count > MAX_PERSISTED_POSITIONS):
        raise BPRPersistenceError("import_report_hash_or_position_count_invalid")
    imported_at = _utc(report.imported_at_utc, "imported_at_utc")
    _utc(report.report_date + "T00:00:00Z", "report_date")
    if not store.verify():
        raise IntegratedStoreError("integrated_journal_integrity_failed")

    contract = _source_contract()
    try:
        revision, registered = store.sources.get(SOURCE_ID)
    except SourceHealthError as exc:
        if "source_not_registered" not in str(exc):
            raise BPRPersistenceError("cftc_bpr_source_registry_unavailable") from exc
        revision = store.sources.register(
            contract,
            expected_revision=0,
            event_id="source-cftc-bpr-register-v1",
            actor_ref=actor_ref,
            recorded_at_utc=report.imported_at_utc,
            idempotency_key="source-cftc-bpr-register-v1",
        )
        registered = contract
    if registered != contract:
        raise BPRPersistenceError("cftc_bpr_source_contract_mismatch_requires_reviewed_revision")
    if registered.status is not SourceStatus.REGISTERED_UNVERIFIED:
        raise BPRPersistenceError("cftc_bpr_source_must_remain_unverified_without_review")
    if not store.sources.verify():
        raise IntegratedStoreError("source_registry_integrity_failed")

    event_id = "cftc-bpr-" + report.raw_sha256
    idempotency_key = "cftc-bpr-import-" + report.raw_sha256
    payload = {
        "schema_version": SCHEMA_VERSION,
        "source_id": SOURCE_ID,
        "official_index_url": OFFICIAL_INDEX_URL,
        "official_explanatory_notes_url": OFFICIAL_NOTES_URL,
        "raw_sha256": report.raw_sha256,
        "report_date": report.report_date,
        "imported_at_utc": imported_at.isoformat().replace("+00:00", "Z"),
        "source_row_count": report.row_count,
        "position_count": report.snapshot_count,
        "positions": [
            {
                "commodity": item.commodity,
                "report_date": item.report_date,
                "bank_type": item.bank_type,
                "bank_count": item.bank_count,
                "long_contracts": item.long_contracts,
                "long_percent": str(item.long_percent),
                "short_contracts": item.short_contracts,
                "short_percent": str(item.short_percent),
                "open_interest": item.open_interest,
                "source_id": item.source_id,
            }
            for item in report.positions
        ],
        "report_frequency": "MONTHLY",
        "position_scope": "AGGREGATE_FUTURES_BANK_GROUPS",
        "publication_timestamp_verified": False,
        "provenance_status": "UNVERIFIED_IMPORT",
        "source_health_observation_created": False,
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Monthly bank aggregates are not live OTC spot FX positions.",
            "U.S. Banks and Non-U.S. Banks are aggregate cohorts, not named institutions.",
            "The raw-file hash proves byte identity, not source authenticity.",
            "Import time is not the CFTC publication timestamp.",
            "BPR is monthly and must not be merged numerically with weekly TFF observations.",
            "The source remains unreviewed and cannot clear the MIEDS source gate.",
        ],
    }
    event = store.phase3.append(
        event_id=event_id,
        event_type="research_artifact",
        subject_id=SOURCE_ID + ":" + report.raw_sha256,
        actor_ref=actor_ref,
        recorded_at_utc=report.imported_at_utc,
        idempotency_key=idempotency_key,
        payload=payload,
    )
    if not store.verify() or not store.sources.verify():
        raise IntegratedStoreError("integrated_journal_integrity_failed_after_cftc_bpr_append")
    _, health, revisions = store.gfimac_snapshot_details(as_of_utc=report.imported_at_utc)
    return PersistedBPRImport(
        event_id=event.event_id,
        event_hash=event.event_hash,
        sequence=event.sequence,
        source_revision=revisions.get(SOURCE_ID, revision),
        position_count=report.snapshot_count,
        source_status=registered.status.value,
        source_health_state=health.get(SOURCE_ID, "SOURCE_HEALTH_MISSING"),
        provenance_status="UNVERIFIED_IMPORT",
        trade_signal="NO_TRADE",
        execution_allowed=False,
    )


def load_persisted_cftc_bpr_import(
    store: MGXIntegratedStore, *, raw_sha256: str,
) -> dict:
    """Load one previously persisted monthly BPR import by exact byte digest."""
    if not isinstance(store, MGXIntegratedStore):
        raise BPRPersistenceError("store_must_be_MGXIntegratedStore")
    if not isinstance(raw_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", raw_sha256) is None:
        raise BPRPersistenceError("raw_sha256_invalid")
    if not store.verify():
        raise IntegratedStoreError("integrated_journal_integrity_failed")
    event = store.phase3.get_event("cftc-bpr-" + raw_sha256)
    if event is None:
        raise BPRPersistenceError("cftc_bpr_import_not_found")
    payload = event.payload
    if (event.event_type != "research_artifact"
            or event.subject_id != SOURCE_ID + ":" + raw_sha256
            or payload.get("schema_version") != SCHEMA_VERSION
            or payload.get("raw_sha256") != raw_sha256
            or payload.get("source_id") != SOURCE_ID
            or payload.get("report_frequency") != "MONTHLY"
            or payload.get("execution_allowed") is not False
            or payload.get("trade_signal") != "NO_TRADE"):
        raise BPRPersistenceError("persisted_cftc_bpr_integrity_mismatch")
    return payload

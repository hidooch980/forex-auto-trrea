"""Persist offline CFTC TFF imports in MGX's append-only research journal.

This adapter records byte-level provenance and aggregate futures positioning.
It deliberately leaves the CFTC source REGISTERED_UNVERIFIED and does not
create a source-health success observation, connect a feed, or grant MIEDS
clearance. The SQLite hash chain is locally tamper-evident, not externally
anchored or production-grade immutable storage.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import re

from mgx.cftc_tff_import import (
    CFTCImportReport,
    OFFICIAL_DATASET_URL,
    SOURCE_ID,
)
from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.integrated_store import (
    IntegratedStoreError,
    MGXIntegratedStore,
)
from mgx.source_health import SourceHealthError

MAX_PERSISTED_SNAPSHOTS = 5_000
SCHEMA_VERSION = "MGX_CFTC_TFF_EVIDENCE_V1"


class CFTCPersistenceError(ValueError):
    """Invalid or inconsistent CFTC evidence persistence request."""


@dataclass(frozen=True)
class PersistedCFTCImport:
    event_id: str
    event_hash: str
    sequence: int
    source_revision: int
    snapshot_count: int
    source_status: str
    source_health_state: str
    provenance_status: str
    trade_signal: str
    execution_allowed: bool


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise CFTCPersistenceError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CFTCPersistenceError(field + "_invalid_utc") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CFTCPersistenceError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _source_contract() -> SourceContract:
    return SourceContract(
        source_id=SOURCE_ID,
        provider_name="U.S. Commodity Futures Trading Commission",
        source_type="official_weekly_aggregate_positioning",
        official_url=OFFICIAL_DATASET_URL,
        data_categories=("institutional_positioning",),
        terms_reference=OFFICIAL_DATASET_URL,
        cost_class=CostClass.FREE,
        rate_limit_reference="offline_import_only_no_network_requests",
        coverage=("CFTC_TFF_FUTURES_ONLY",),
        auth_method="none",
        update_cadence_seconds=7 * 24 * 60 * 60,
        status=SourceStatus.REGISTERED_UNVERIFIED,
    )


def persist_cftc_tff_import(
    store: MGXIntegratedStore,
    report: CFTCImportReport,
    *,
    actor_ref: str,
) -> PersistedCFTCImport:
    """Append one hash-addressed CFTC TFF import and register its unverified source."""
    if not isinstance(store, MGXIntegratedStore):
        raise CFTCPersistenceError("store_must_be_MGXIntegratedStore")
    if not isinstance(report, CFTCImportReport):
        raise CFTCPersistenceError("report_must_be_CFTCImportReport")
    if not isinstance(actor_ref, str) or not actor_ref.strip() or len(actor_ref) > 200:
        raise CFTCPersistenceError("actor_ref_invalid")
    if report.source_id != SOURCE_ID or report.dataset_id != "gpe5-46if":
        raise CFTCPersistenceError("unexpected_cftc_dataset_identity")
    if (report.provenance_status != "UNVERIFIED_IMPORT"
            or report.trade_signal != "NO_TRADE"
            or report.execution_allowed is not False):
        raise CFTCPersistenceError("unsafe_import_report_state")
    if (not re.fullmatch(r"[a-f0-9]{64}", report.raw_sha256)
            or not report.snapshots
            or len(report.snapshots) != report.snapshot_count
            or report.snapshot_count > MAX_PERSISTED_SNAPSHOTS):
        raise CFTCPersistenceError("import_report_hash_or_snapshot_count_invalid")
    imported_at = _utc(report.imported_at_utc, "imported_at_utc")
    if not store.verify():
        raise IntegratedStoreError("integrated_journal_integrity_failed")

    contract = _source_contract()
    try:
        revision, registered = store.sources.get(SOURCE_ID)
    except SourceHealthError as exc:
        if "source_not_registered" not in str(exc):
            raise CFTCPersistenceError("cftc_source_registry_unavailable") from exc
        revision = store.sources.register(
            contract,
            expected_revision=0,
            event_id="source-cftc-tff-register-v1",
            actor_ref=actor_ref,
            recorded_at_utc=report.imported_at_utc,
            idempotency_key="source-cftc-tff-register-v1",
        )
        registered = contract
    if registered != contract:
        raise CFTCPersistenceError("cftc_source_contract_mismatch_requires_reviewed_revision")
    if registered.status is not SourceStatus.REGISTERED_UNVERIFIED:
        raise CFTCPersistenceError("cftc_source_must_remain_unverified_without_review")
    if not store.sources.verify():
        raise IntegratedStoreError("source_registry_integrity_failed")

    event_id = "cftc-tff-" + report.raw_sha256
    idempotency_key = "cftc-tff-import-" + report.raw_sha256
    payload = {
        "schema_version": SCHEMA_VERSION,
        "source_id": SOURCE_ID,
        "dataset_id": report.dataset_id,
        "official_dataset_url": OFFICIAL_DATASET_URL,
        "raw_sha256": report.raw_sha256,
        "imported_at_utc": imported_at.isoformat().replace("+00:00", "Z"),
        "report_dates": list(report.report_dates),
        "source_row_count": report.row_count,
        "snapshot_count": report.snapshot_count,
        "snapshots": [asdict(snapshot) for snapshot in report.snapshots],
        "provenance_status": "UNVERIFIED_IMPORT",
        "publication_timestamp_verified": False,
        "source_health_observation_created": False,
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Weekly futures positioning is not live OTC spot FX positioning.",
            "CFTC categories do not identify individual banks or named traders.",
            "The raw-file hash proves byte identity, not source authenticity.",
            "No publication timestamp or signed source attestation was supplied.",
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
        raise IntegratedStoreError("integrated_journal_integrity_failed_after_cftc_append")
    _, health, revisions = store.gfimac_snapshot_details(as_of_utc=report.imported_at_utc)
    return PersistedCFTCImport(
        event_id=event.event_id,
        event_hash=event.event_hash,
        sequence=event.sequence,
        source_revision=revisions.get(SOURCE_ID, revision),
        snapshot_count=report.snapshot_count,
        source_status=registered.status.value,
        source_health_state=health.get(SOURCE_ID, "SOURCE_HEALTH_MISSING"),
        provenance_status="UNVERIFIED_IMPORT",
        trade_signal="NO_TRADE",
        execution_allowed=False,
    )


def load_persisted_cftc_tff_import(
    store: MGXIntegratedStore, *, raw_sha256: str,
) -> dict:
    """Load one previously persisted import by its exact raw-file digest."""
    if not isinstance(store, MGXIntegratedStore):
        raise CFTCPersistenceError("store_must_be_MGXIntegratedStore")
    if not isinstance(raw_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", raw_sha256) is None:
        raise CFTCPersistenceError("raw_sha256_invalid")
    if not store.verify():
        raise IntegratedStoreError("integrated_journal_integrity_failed")
    event = store.phase3.get_event("cftc-tff-" + raw_sha256)
    if event is None:
        raise CFTCPersistenceError("cftc_import_not_found")
    payload = event.payload
    if (event.event_type != "research_artifact"
            or event.subject_id != SOURCE_ID + ":" + raw_sha256
            or payload.get("schema_version") != SCHEMA_VERSION
            or payload.get("raw_sha256") != raw_sha256
            or payload.get("source_id") != SOURCE_ID
            or payload.get("execution_allowed") is not False
            or payload.get("trade_signal") != "NO_TRADE"):
        raise CFTCPersistenceError("persisted_cftc_import_integrity_mismatch")
    return payload

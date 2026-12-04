"""Read-only provider adapter contracts and deterministic batch validation.

No networking, credentials, polling, scheduling, or provider-specific API calls
are implemented here. Adapters normalize data supplied by an approved caller.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Mapping, Protocol

from mgx.gfimac import DataRecord, DataStatus, SourceContract, SourceStatus, _utc


class ProviderAdapterError(ValueError):
    """Invalid provider request or batch envelope."""


@dataclass(frozen=True)
class ProviderRequest:
    request_id: str
    symbol: str
    asset_class: str
    category: str
    market_scope: str
    as_of_utc: str
    max_age_seconds: int

    def validate(self) -> None:
        for name in ("request_id", "symbol", "asset_class", "category", "market_scope"):
            value = getattr(self, name)
            _safe_label(value, f"request_{name}")
        if self.market_scope == "UNSPECIFIED":
            raise ProviderAdapterError("market_scope_must_be_explicit")
        _utc(self.as_of_utc, "as_of_utc")
        if (isinstance(self.max_age_seconds, bool)
                or not isinstance(self.max_age_seconds, int)
                or self.max_age_seconds < 0):
            raise ProviderAdapterError("max_age_seconds_must_be_nonnegative_integer")


@dataclass(frozen=True)
class ProviderBatch:
    request_id: str
    source_id: str
    source_revision: int
    adapter_id: str
    adapter_version: str
    source_version: str
    rights_basis: str
    received_at_utc: str
    complete: bool
    records: tuple[DataRecord, ...]


@dataclass(frozen=True)
class ProviderValidationReport:
    disposition: str
    accepted_record_ids: tuple[str, ...]
    rejected_records: tuple[tuple[str, str], ...]
    source_id: str
    source_revision: int
    adapter_id: str
    adapter_version: str
    received_at_utc: str
    promotion_eligible: bool


class ReadOnlyProviderAdapter(Protocol):
    """Normalization interface; implementations receive payloads from callers."""

    adapter_id: str
    adapter_version: str

    def normalize(
        self, payload: Mapping[str, object], request: ProviderRequest, *,
        source: SourceContract, source_revision: int,
        received_at_utc: str, rights_basis: str,
    ) -> ProviderBatch:
        """Return normalized records; this contract does not perform I/O."""
        ...


def _safe_label(value: str, field: str) -> None:
    if (not isinstance(value, str) or not value.strip() or len(value) > 128
            or re.fullmatch(r"[A-Za-z0-9._:/-]+", value) is None):
        raise ProviderAdapterError(f"{field}_must_be_a_nonsecret_identifier")


def _utc_datetime(value: str, field: str) -> datetime:
    return _utc(value, field)


def validate_provider_batch(
    batch: ProviderBatch, *, request: ProviderRequest,
    source: SourceContract, expected_source_revision: int,
) -> ProviderValidationReport:
    """Validate a normalized batch against its exact request and reviewed source.

    A batch is promotion-eligible only when complete and every record passes.
    The report never asserts that an adapter actually contacted a network.
    """
    if not isinstance(request, ProviderRequest):
        raise ProviderAdapterError("provider_request_type_required")
    if not isinstance(source, SourceContract):
        raise ProviderAdapterError("source_contract_type_required")
    if not isinstance(batch, ProviderBatch):
        raise ProviderAdapterError("provider_batch_type_required")
    request.validate()
    source.validate()
    if source.status is not SourceStatus.REVIEWED:
        raise ProviderAdapterError("source_must_be_reviewed_before_provider_batch")
    if (isinstance(expected_source_revision, bool)
            or not isinstance(expected_source_revision, int)
            or expected_source_revision < 1):
        raise ProviderAdapterError("expected_source_revision_must_be_positive_integer")
    for name in ("request_id", "source_id", "adapter_id", "adapter_version",
                 "source_version", "rights_basis"):
        value = getattr(batch, name)
        _safe_label(value, f"batch_{name}")
    if batch.request_id != request.request_id:
        raise ProviderAdapterError("provider_request_id_mismatch")
    if batch.source_id != source.source_id:
        raise ProviderAdapterError("provider_source_id_mismatch")
    if (isinstance(batch.source_revision, bool)
            or not isinstance(batch.source_revision, int)
            or batch.source_revision < 1
            or batch.source_revision != expected_source_revision):
        raise ProviderAdapterError("provider_source_revision_mismatch")
    if batch.rights_basis.strip().upper() in {"UNVERIFIED", "UNKNOWN"}:
        raise ProviderAdapterError("provider_rights_basis_unverified")
    if not isinstance(batch.complete, bool):
        raise ProviderAdapterError("provider_batch_complete_must_be_boolean")
    if not isinstance(batch.records, tuple) or not batch.records:
        raise ProviderAdapterError("provider_batch_records_must_be_nonempty_tuple")
    if len(batch.records) > 10000:
        raise ProviderAdapterError("provider_batch_record_limit_exceeded")

    as_of = _utc_datetime(request.as_of_utc, "as_of_utc")
    received = _utc_datetime(batch.received_at_utc, "batch_received_at_utc")
    if received > as_of:
        raise ProviderAdapterError("provider_batch_received_in_future")
    if request.category not in source.data_categories:
        raise ProviderAdapterError("source_category_not_registered")
    if request.symbol not in source.coverage:
        raise ProviderAdapterError("source_symbol_not_in_coverage")

    accepted: list[str] = []
    rejected: list[tuple[str, str]] = []
    record_id_counts: dict[str, int] = {}
    for item in batch.records:
        item_id = getattr(item, "record_id", None)
        if isinstance(item_id, str):
            record_id_counts[item_id] = record_id_counts.get(item_id, 0) + 1
    duplicate_ids = {
        record_id for record_id, count in record_id_counts.items() if count > 1
    }
    for index, record in enumerate(batch.records):
        record_id = getattr(record, "record_id", f"row-{index}")
        try:
            if not isinstance(record, DataRecord):
                raise ProviderAdapterError("record_must_be_gfimac_data_record")
            record.validate()
            if record.record_id in duplicate_ids:
                raise ProviderAdapterError("duplicate_record_id")
            if record.source_id != source.source_id:
                raise ProviderAdapterError("record_source_id_mismatch")
            if record.source_version != batch.source_version:
                raise ProviderAdapterError("record_source_version_mismatch")
            if record.symbol != request.symbol:
                raise ProviderAdapterError("record_symbol_mismatch")
            if record.asset_class != request.asset_class:
                raise ProviderAdapterError("record_asset_class_mismatch")
            if record.category != request.category:
                raise ProviderAdapterError("record_category_mismatch")
            if record.market_scope != request.market_scope:
                raise ProviderAdapterError("record_market_scope_mismatch")
            if record.category not in source.data_categories or record.symbol not in source.coverage:
                raise ProviderAdapterError("record_outside_source_contract")
            if record.rights_basis != batch.rights_basis:
                raise ProviderAdapterError("record_rights_basis_mismatch")
            if record.quality_status not in (DataStatus.VALID, DataStatus.VALID_WITH_WARNING):
                raise ProviderAdapterError("record_quality_not_acceptable")
            event_time = _utc_datetime(record.event_time_utc, "event_time_utc")
            receive_time = _utc_datetime(record.receive_time_utc, "receive_time_utc")
            processing_time = _utc_datetime(record.processing_time_utc, "processing_time_utc")
            if event_time > receive_time:
                raise ProviderAdapterError("record_event_after_receive")
            if receive_time > received:
                raise ProviderAdapterError("record_received_after_batch")
            if processing_time < receive_time:
                raise ProviderAdapterError("record_processed_before_receive")
            if processing_time > as_of:
                raise ProviderAdapterError("record_processing_time_in_future")
            age = (as_of - event_time).total_seconds()
            if age > request.max_age_seconds:
                raise ProviderAdapterError("record_stale")
            accepted.append(record.record_id)
        except (ProviderAdapterError, ValueError, TypeError) as exc:
            rejected.append((str(record_id), str(exc) or "record_invalid"))

    if not accepted:
        disposition = "REJECTED"
    elif rejected or not batch.complete:
        disposition = "PARTIAL"
    else:
        disposition = "ACCEPTED"
    eligible = disposition == "ACCEPTED"
    return ProviderValidationReport(
        disposition=disposition,
        accepted_record_ids=tuple(accepted),
        rejected_records=tuple(rejected),
        source_id=source.source_id,
        source_revision=batch.source_revision,
        adapter_id=batch.adapter_id,
        adapter_version=batch.adapter_version,
        received_at_utc=batch.received_at_utc,
        promotion_eligible=eligible,
    )

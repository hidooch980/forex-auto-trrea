"""Typed, fail-closed CFTC TFF Futures-Only positioning evidence.

This module normalizes one explicitly identified market row. It does not fetch
provider data, infer publication time, map futures to spot FX, or promote a
source into the connected registry.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from datetime import date, datetime, timezone
import re
from typing import Any, Mapping

from mgx.gfimac import DataRecord, DataStatus


class CFTCPositioningError(ValueError):
    """CFTC positioning evidence is incomplete or semantically unsafe."""


POSITION_FIELDS = (
    "open_interest_all",
    "dealer_positions_long_all",
    "dealer_positions_short_all",
    "dealer_positions_spread_all",
    "asset_mgr_positions_long",
    "asset_mgr_positions_short",
    "asset_mgr_positions_spread",
    "lev_money_positions_long",
    "lev_money_positions_short",
    "lev_money_positions_spread",
    "other_rept_positions_long",
    "other_rept_positions_short",
    "other_rept_positions_spread",
    "nonrept_positions_long_all",
    "nonrept_positions_short_all",
)


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise CFTCPositioningError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CFTCPositioningError(field + "_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CFTCPositioningError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _count(row: Mapping[str, Any], field: str) -> int:
    value = row.get(field)
    if isinstance(value, bool):
        raise CFTCPositioningError(field + "_must_be_nonnegative_integer")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
        parsed = int(value.strip())
    else:
        raise CFTCPositioningError(field + "_must_be_nonnegative_integer")
    if parsed < 0:
        raise CFTCPositioningError(field + "_must_be_nonnegative_integer")
    return parsed


@dataclass(frozen=True)
class CFTCPositioningRecord:
    source_id: str
    dataset_id: str
    dataset_variant: str
    market_name: str
    report_period_date: str
    publication_time_utc: str
    retrieved_at_utc: str
    processed_at_utc: str
    positions: Mapping[str, int]
    source_url: str
    market_scope: str = "CME_LISTED_FUTURES_ONLY"
    category: str = "derivatives_positioning"
    live_otc_fx: bool = False
    complete_market_report: bool = False

    @classmethod
    def from_tff_row(
        cls,
        row: Mapping[str, Any],
        *,
        publication_time_utc: str,
        retrieved_at_utc: str,
        processed_at_utc: str,
    ) -> "CFTCPositioningRecord":
        if not isinstance(row, Mapping):
            raise CFTCPositioningError("row_must_be_mapping")
        market = row.get("market_and_exchange_names")
        if not isinstance(market, str) or not market.strip():
            raise CFTCPositioningError("market_name_required")
        raw_period = row.get("report_date_as_yyyy_mm_dd")
        if not isinstance(raw_period, str) or not raw_period.strip():
            raise CFTCPositioningError("report_period_date_required")
        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?",
            raw_period,
        ):
            raise CFTCPositioningError("report_period_date_invalid")
        try:
            period = date.fromisoformat(raw_period[:10]).isoformat()
        except ValueError as exc:
            raise CFTCPositioningError("report_period_date_invalid") from exc
        positions = {field: _count(row, field) for field in POSITION_FIELDS}
        publication = _utc(publication_time_utc, "publication_time_utc")
        retrieved = _utc(retrieved_at_utc, "retrieved_at_utc")
        processed = _utc(processed_at_utc, "processed_at_utc")
        period_date = date.fromisoformat(period)
        if publication.date() < period_date:
            raise CFTCPositioningError("publication_precedes_report_period")
        if retrieved < publication:
            raise CFTCPositioningError("retrieval_precedes_publication")
        if processed < retrieved:
            raise CFTCPositioningError("processing_precedes_retrieval")
        if retrieved.date() < period_date:
            raise CFTCPositioningError("retrieval_precedes_report_period")
        return cls(
            source_id="cftc",
            dataset_id="gpe5-46if",
            dataset_variant="TFF_FUTURES_ONLY",
            market_name=market.strip(),
            report_period_date=period,
            publication_time_utc=publication.isoformat().replace("+00:00", "Z"),
            retrieved_at_utc=retrieved.isoformat().replace("+00:00", "Z"),
            processed_at_utc=processed.isoformat().replace("+00:00", "Z"),
            positions=positions,
            source_url="https://publicreporting.cftc.gov/Commitments-of-Traders/TFF-Futures-Only/gpe5-46if",
        )

    def validate(self) -> None:
        if self.source_id != "cftc" or self.dataset_id != "gpe5-46if":
            raise CFTCPositioningError("source_or_dataset_identity_mismatch")
        if self.dataset_variant != "TFF_FUTURES_ONLY":
            raise CFTCPositioningError("unsupported_dataset_variant")
        if self.category != "derivatives_positioning":
            raise CFTCPositioningError("category_mismatch")
        if self.market_scope != "CME_LISTED_FUTURES_ONLY":
            raise CFTCPositioningError("market_scope_mismatch")
        if self.live_otc_fx or self.complete_market_report:
            raise CFTCPositioningError("sample_cannot_claim_live_or_complete_coverage")
        if not isinstance(self.market_name, str) or not self.market_name.strip():
            raise CFTCPositioningError("market_name_required")
        if set(self.positions) != set(POSITION_FIELDS):
            raise CFTCPositioningError("position_fields_incomplete_or_unexpected")
        for field in POSITION_FIELDS:
            value = self.positions[field]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise CFTCPositioningError(field + "_must_be_nonnegative_integer")
        publication = _utc(self.publication_time_utc, "publication_time_utc")
        retrieved = _utc(self.retrieved_at_utc, "retrieved_at_utc")
        processed = _utc(self.processed_at_utc, "processed_at_utc")
        period = date.fromisoformat(self.report_period_date)
        if publication.date() < period or retrieved < publication or processed < retrieved:
            raise CFTCPositioningError("positioning_timestamp_order_invalid")

    def to_gfimac_data_record(self, *, record_id: str | None = None) -> DataRecord:
        """Create an explicitly unverified GFIMAC record without symbol inference.

        The record is deliberately not source-reviewed or rights-cleared. It
        can be inspected by GFIMAC contracts, but assess_record/fuse_evidence
        must keep it UNVERIFIED until independent governance requirements pass.
        """
        self.validate()
        identity = "|".join((
            self.source_id, self.dataset_id, self.dataset_variant,
            self.market_name, self.report_period_date,
        ))
        stable_id = record_id or "cftc-positioning-" + hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()
        result = DataRecord(
            record_id=stable_id,
            source_id=self.source_id,
            source_version=self.dataset_id + ":" + self.dataset_variant,
            symbol=self.market_name,
            asset_class="FUTURES",
            category=self.category,
            event_time_utc=self.publication_time_utc,
            receive_time_utc=self.retrieved_at_utc,
            processing_time_utc=self.processed_at_utc,
            timezone_name="UTC",
            value={
                "report_period_date": self.report_period_date,
                "positions": dict(self.positions),
                "is_live_otc_fx": False,
                "is_complete_market_report": False,
            },
            unit="contracts",
            quality_status=DataStatus.UNVERIFIED,
            confidence_metadata={
                "market_scope": self.market_scope,
                "publication_time_independently_verified": False,
                "rights_reviewed": False,
                "symbol_mapping_applied": False,
            },
            version="1",
            market_scope=self.market_scope,
            rights_basis="UNVERIFIED",
        )
        result.validate()
        return result

    def to_evidence_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "source_id": self.source_id,
            "dataset_id": self.dataset_id,
            "dataset_variant": self.dataset_variant,
            "category": self.category,
            "market_name": self.market_name,
            "market_scope": self.market_scope,
            "report_period_date": self.report_period_date,
            "publication_time_utc": self.publication_time_utc,
            "retrieved_at_utc": self.retrieved_at_utc,
            "processed_at_utc": self.processed_at_utc,
            "positions": dict(self.positions),
            "is_live_otc_fx": False,
            "is_complete_market_report": False,
            "source_url": self.source_url,
            "limitations": [
                "CFTC TFF Futures-Only is weekly listed-futures positioning, not live OTC spot FX positioning.",
                "One normalized row is not a complete market report.",
                "Publication time must come from separately verified publication evidence; it is never inferred from the report-period date.",
                "No symbol mapping, source promotion, GFIMAC ingestion, or trading signal is performed here.",
            ],
        }

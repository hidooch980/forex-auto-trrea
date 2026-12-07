"""MGX Global Financial Intelligence & Market Awareness Center (GFIMAC).

Provider-neutral, point-in-time data contracts and deterministic evidence
quality/fusion primitives. This module does not fetch external data, infer
unobserved market facts, create prices, or grant trading authority. Existing
MIEDS, risk, broker, account-survival, OMNIBRAIN and Phase 3 modules remain
canonical owners of their respective domains.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from typing import Iterable, Mapping
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class GFIMACError(ValueError):
    """Invalid source, data contract, freshness policy or evidence record."""


class DataStatus(str, Enum):
    VALID = "VALID"
    VALID_WITH_WARNING = "VALID_WITH_WARNING"
    STALE = "STALE"
    INCOMPLETE = "INCOMPLETE"
    CONFLICTED = "CONFLICTED"
    INVALID = "INVALID"
    UNVERIFIED = "UNVERIFIED"


class SourceStatus(str, Enum):
    REGISTERED_UNVERIFIED = "REGISTERED_UNVERIFIED"
    REVIEWED = "REVIEWED"
    CONNECTED = "CONNECTED"
    DISABLED = "DISABLED"


class CostClass(str, Enum):
    FREE = "FREE"
    PAID = "PAID"
    UNKNOWN = "UNKNOWN"


class DomainState(str, Enum):
    CONTRACT_ONLY = "CONTRACT_ONLY"
    PARTIAL = "PARTIAL"
    IMPLEMENTED = "IMPLEMENTED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class IntelligenceDomain:
    domain_id: str
    name: str
    canonical_owner: str
    existing_modules: tuple[str, ...]
    state: DomainState
    required_evidence: tuple[str, ...]
    hard_stops: tuple[str, ...]


# Twenty domains map to the twenty intelligence categories in GFIMAC v1.0.
# CONTRACT_ONLY/PARTIAL are honest capability states, not provider claims.
DOMAINS = (
    IntelligenceDomain("NEWS", "Global News Intelligence", "GFIMAC", ("mgx/mieds.py",), DomainState.CONTRACT_ONLY, ("publisher_id", "published_at_utc", "received_at_utc", "verification_state"), ("rumor_as_fact", "missing_publication_time")),
    IntelligenceDomain("PRICE", "Price & Market Structure", "MIEDS", ("mgx/market_structure.py", "mgx/market_data_ingest.py", "mgx/chart_geometry.py"), DomainState.PARTIAL, ("instrument_id", "venue_or_broker", "event_time_utc", "source_id"), ("unconfirmed_pivot_as_confirmed", "future_data")),
    IntelligenceDomain("CURRENCY", "Currency Strength", "MIEDS", ("mgx/mieds.py",), DomainState.PARTIAL, ("pair_universe", "base_quote_currency", "as_of_utc"), ("incomplete_universe_without_warning",)),
    IntelligenceDomain("LIQUIDITY", "Liquidity & Smart Money", "MIEDS", ("mgx/market_structure.py", "mgx/chart_geometry.py"), DomainState.PARTIAL, ("confirmed_pivots", "timeframe", "invalidation"), ("lookahead", "unconfirmed_zone_as_fact")),
    IntelligenceDomain("VOLUME", "Volume & Order Flow", "GFIMAC", ("mgx/market_data_ingest.py",), DomainState.CONTRACT_ONLY, ("volume_type", "venue_scope", "source_id"), ("spot_fx_tick_volume_mislabeled_as_global_volume",)),
    IntelligenceDomain("CROSS_MARKET", "Cross-Market Intelligence", "GFIMAC", (), DomainState.CONTRACT_ONLY, ("canonical_instrument_ids", "synchronized_as_of_utc"), ("unlike_contracts_compared_as_identical",)),
    IntelligenceDomain("SESSIONS", "Trading Sessions", "GFIMAC", ("mgx/session_calendar.py",), DomainState.PARTIAL, ("iana_timezone", "calendar_date", "session_definition_version", "as_of_utc"), ("fixed_offset_used_for_dst_region", "ambiguous_dst_boundary_without_explicit_fold", "unverified_exchange_holiday_assumption")),
    IntelligenceDomain("BROKER", "Broker Intelligence", "BROKER_INTELLIGENCE", ("mgx/brokers.py",), DomainState.PARTIAL, ("legal_entity_id", "evidence_date", "source_reference"), ("entity_mismatch", "stale_critical_evidence")),
    IntelligenceDomain("VOLATILITY", "Volatility Intelligence", "ANALYSIS_UNITS", ("mgx/analysis_units.py",), DomainState.PARTIAL, ("instrument_id", "window", "method", "as_of_utc"), ("future_observations",)),
    IntelligenceDomain("CORRELATION", "Correlation & Exposure", "PORTFOLIO_RISK", ("mgx/phase2_services.py", "modules/portfolio_risk_guard"), DomainState.PARTIAL, ("instrument_pair", "window", "sample_count", "as_of_utc"), ("insufficient_sample_as_certain",)),
    IntelligenceDomain("POSITIONING", "Positioning Intelligence", "GFIMAC", (), DomainState.CONTRACT_ONLY, ("report_period", "publication_time_utc", "source_id"), ("delayed_report_presented_as_live",)),
    IntelligenceDomain("OPTIONS", "Options & Derivatives", "GFIMAC", (), DomainState.CONTRACT_ONLY, ("venue", "expiry", "contract_spec", "source_id"), ("otc_and_exchange_data_conflated",)),
    IntelligenceDomain("GEOPOLITICAL", "Geopolitical Intelligence", "GFIMAC", (), DomainState.CONTRACT_ONLY, ("publisher_id", "event_time_utc", "verification_state"), ("unverified_claim_as_fact",)),
    IntelligenceDomain("SENTIMENT", "Market Sentiment", "GFIMAC", (), DomainState.CONTRACT_ONLY, ("population_scope", "sample_time_utc", "provider_id"), ("sample_scope_omitted",)),
    IntelligenceDomain("SEASONALITY", "Seasonality Intelligence", "QUANT_RESEARCH", ("mgx/financial_intelligence_architecture.py",), DomainState.CONTRACT_ONLY, ("sample_period", "sample_count", "out_of_sample_status"), ("in_sample_pattern_as_validated_edge",)),
    IntelligenceDomain("QUANT", "Quantitative Research", "QUANT_RESEARCH", ("mgx/phase2_services.py",), DomainState.PARTIAL, ("dataset_hash", "sample_count", "cost_model", "validation_protocol"), ("lookahead", "survivorship_bias", "unreported_costs")),
    IntelligenceDomain("PROP", "Prop Firm Intelligence", "ACCOUNT_SURVIVAL", ("mgx/account_survival.py", "mgx/brokers.py"), DomainState.PARTIAL, ("official_rule_reference", "retrieved_at_utc", "effective_from_utc", "rule_version"), ("unverified_rules", "stale_rules")),
    IntelligenceDomain("PORTFOLIO", "Portfolio & Multi-Account", "ACCOUNT_SURVIVAL", ("mgx/account_survival.py", "mgx/phase2_services.py"), DomainState.PARTIAL, ("account_id", "base_currency", "as_of_utc"), ("cross_account_policy_leakage",)),
    IntelligenceDomain("EXECUTION", "Execution Intelligence", "BROKER_INTELLIGENCE", ("mgx/execution_lab.py", "mgx/brokers.py"), DomainState.PARTIAL, ("broker_id", "fill_or_quote_evidence", "measurement_window"), ("simulation_claimed_as_live_fill",)),
    IntelligenceDomain("SECURITY", "Security & Operational Intelligence", "GOVERNANCE", ("governance_control_plane.py", "mgx/phase3_runtime.py"), DomainState.PARTIAL, ("actor_ref", "event_time_utc", "audit_ref"), ("secret_in_repository", "untrusted_actor_claim")),
)


@dataclass(frozen=True)
class SourceContract:
    source_id: str
    provider_name: str
    source_type: str
    official_url: str
    data_categories: tuple[str, ...]
    terms_reference: str
    cost_class: CostClass
    rate_limit_reference: str
    coverage: tuple[str, ...]
    auth_method: str
    update_cadence_seconds: int
    status: SourceStatus = SourceStatus.REGISTERED_UNVERIFIED
    reviewed_at_utc: str | None = None
    connected_at_utc: str | None = None

    def validate(self) -> None:
        for name in ("source_id", "provider_name", "source_type", "terms_reference", "rate_limit_reference", "auth_method"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise GFIMACError(f"{name}_required")
        parsed = urlparse(self.official_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise GFIMACError("official_url_must_be_https_without_embedded_credentials")
        if not isinstance(self.cost_class, CostClass) or not isinstance(self.status, SourceStatus):
            raise GFIMACError("source_cost_and_status_must_use_supported_enums")
        if (not self.data_categories or not self.coverage
                or any(not isinstance(item, str) or not item.strip() for item in self.data_categories + self.coverage)):
            raise GFIMACError("source_categories_and_coverage_required")
        if isinstance(self.update_cadence_seconds, bool) or not isinstance(self.update_cadence_seconds, int) or self.update_cadence_seconds <= 0:
            raise GFIMACError("update_cadence_seconds_must_be_positive_integer")
        if self.status in (SourceStatus.REVIEWED, SourceStatus.CONNECTED) and not self.reviewed_at_utc:
            raise GFIMACError("reviewed_source_requires_review_timestamp")
        if self.status is SourceStatus.CONNECTED and not self.connected_at_utc:
            raise GFIMACError("connected_source_requires_connection_timestamp")
        for field in ("reviewed_at_utc", "connected_at_utc"):
            value = getattr(self, field)
            if value is not None:
                _utc(value, field)


@dataclass(frozen=True)
class FreshnessPolicy:
    category: str
    max_age_seconds: int
    future_tolerance_seconds: int = 0

    def validate(self) -> None:
        if not isinstance(self.category, str) or not self.category.strip():
            raise GFIMACError("freshness_category_required")
        for name in ("max_age_seconds", "future_tolerance_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise GFIMACError(f"{name}_must_be_nonnegative_integer")


@dataclass(frozen=True)
class DataRecord:
    record_id: str
    source_id: str
    source_version: str
    symbol: str
    asset_class: str
    category: str
    event_time_utc: str
    receive_time_utc: str
    processing_time_utc: str
    timezone_name: str
    value: object
    unit: str
    quality_status: DataStatus
    confidence_metadata: Mapping[str, object]
    version: str
    market_scope: str = "UNSPECIFIED"
    rights_basis: str = "UNVERIFIED"

    def validate(self) -> None:
        for name in ("record_id", "source_id", "source_version", "symbol", "asset_class", "category", "timezone_name", "unit", "version", "market_scope", "rights_basis"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise GFIMACError(f"{name}_required")
        if not isinstance(self.quality_status, DataStatus):
            raise GFIMACError("quality_status_must_use_supported_enum")
        if self.market_scope == "UNSPECIFIED":
            raise GFIMACError("market_scope_must_be_explicit")
        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise GFIMACError("timezone_name_must_be_valid_iana_zone") from exc
        for name in ("event_time_utc", "receive_time_utc", "processing_time_utc"):
            _utc(getattr(self, name), name)
        if _utc(self.event_time_utc, "event_time_utc") > _utc(self.receive_time_utc, "receive_time_utc"):
            raise GFIMACError("event_time_after_receive_time")
        if _utc(self.receive_time_utc, "receive_time_utc") > _utc(self.processing_time_utc, "processing_time_utc"):
            raise GFIMACError("receive_time_after_processing_time")
        if not isinstance(self.confidence_metadata, Mapping):
            raise GFIMACError("confidence_metadata_must_be_mapping")
        _canonical(self.value)
        _canonical(dict(self.confidence_metadata))


def _utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise GFIMACError(f"{name}_required")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GFIMACError(f"{name}_invalid_iso8601") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise GFIMACError(f"{name}_must_be_utc")
    return dt.astimezone(timezone.utc)


def _canonical(value: object) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise GFIMACError("value_not_finite_json") from exc


class SourceRegistry:
    """Immutable-in-use source catalogue; revisions replace entries explicitly."""

    def __init__(self, sources: Iterable[SourceContract] = ()) -> None:
        self._sources: dict[str, SourceContract] = {}
        for source in sources:
            self.register(source)

    def register(self, source: SourceContract) -> None:
        source.validate()
        if source.source_id in self._sources:
            raise GFIMACError("source_id_already_registered_use_versioned_revision")
        self._sources[source.source_id] = source

    def get(self, source_id: str) -> SourceContract:
        try:
            return self._sources[source_id]
        except KeyError as exc:
            raise GFIMACError("source_not_registered") from exc

    def snapshot(self) -> tuple[SourceContract, ...]:
        return tuple(self._sources[key] for key in sorted(self._sources))


def assess_record(
    record: DataRecord, *, policy: FreshnessPolicy, as_of_utc: str,
    source: SourceContract | None = None,
    source_health_state: str | None = None,
    require_source_health: bool = True,
) -> DataStatus:
    record.validate()
    policy.validate()
    if not isinstance(require_source_health, bool):
        raise GFIMACError("require_source_health_must_be_boolean")
    if source_health_state is not None and (
        not isinstance(source_health_state, str) or not source_health_state.strip()
    ):
        raise GFIMACError("source_health_state_must_be_nonempty_string")
    now = _utc(as_of_utc, "as_of_utc")
    event = _utc(record.event_time_utc, "event_time_utc")
    age = (now - event).total_seconds()
    if age < -policy.future_tolerance_seconds:
        return DataStatus.INVALID
    if source is None:
        return DataStatus.UNVERIFIED
    if source is not None:
        source.validate()
        if source.source_id != record.source_id:
            return DataStatus.INVALID
        if source.status is SourceStatus.DISABLED:
            return DataStatus.INVALID
        if record.category not in source.data_categories:
            return DataStatus.INVALID
        if record.symbol not in source.coverage:
            return DataStatus.INVALID
        # A source cannot qualify historical evidence before its review or
        # connection timestamp. This prevents future-dated registry metadata
        # from leaking into point-in-time replay.
        if source.reviewed_at_utc is not None and _utc(source.reviewed_at_utc, "reviewed_at_utc") > now:
            return DataStatus.INVALID
        if source.connected_at_utc is not None and _utc(source.connected_at_utc, "connected_at_utc") > now:
            return DataStatus.INVALID
        if source.cost_class is CostClass.UNKNOWN or record.rights_basis in ("", "UNVERIFIED"):
            return DataStatus.UNVERIFIED
    if age > policy.max_age_seconds:
        return DataStatus.STALE
    if require_source_health:
        if source_health_state in {"INVALID_FUTURE_OBSERVATION", "DISABLED", "FAILURE_REPORTED"}:
            return DataStatus.INVALID
        if source_health_state == "OBSERVATION_STALE":
            return DataStatus.STALE
        if source_health_state != "RECENT_SUCCESS_REPORTED":
            return DataStatus.UNVERIFIED
    if record.quality_status in (DataStatus.INVALID, DataStatus.CONFLICTED, DataStatus.INCOMPLETE, DataStatus.UNVERIFIED):
        return record.quality_status
    if source is not None and source.status is SourceStatus.REGISTERED_UNVERIFIED:
        return DataStatus.UNVERIFIED
    return record.quality_status


@dataclass(frozen=True)
class EvidenceConflict:
    conflict_key: str
    record_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    values: tuple[str, ...]
    disposition: str


@dataclass(frozen=True)
class FusionResult:
    accepted_record_ids: tuple[str, ...]
    warning_record_ids: tuple[str, ...]
    rejected_record_ids: tuple[str, ...]
    conflicts: tuple[EvidenceConflict, ...]
    status: str
    evidence_hash: str


def fuse_evidence(
    records: Iterable[DataRecord],
    *,
    policies: Mapping[str, FreshnessPolicy],
    as_of_utc: str,
    source_registry: SourceRegistry | None = None,
    conflict_tolerance: Mapping[str, float] | None = None,
    time_tolerance_seconds: Mapping[str, int] | None = None,
    source_health_by_id: Mapping[str, str] | None = None,
    require_source_health: bool = True,
) -> FusionResult:
    """Assess and group comparable evidence; never average unlike contracts.

    Conflict key includes symbol, asset class, category, unit and market_scope.
    Records are compared only across different sources and within the explicit
    category time window (zero seconds by default). This avoids treating normal
    time-series price movement or repeated observations from one source as a
    cross-source contradiction. Numeric values use a relative category
    tolerance; non-numeric values must match.
    """
    if not isinstance(require_source_health, bool):
        raise GFIMACError("require_source_health_must_be_boolean")
    if source_health_by_id is not None and (
        not isinstance(source_health_by_id, Mapping) or any(
            not isinstance(key, str) or not key.strip()
            or not isinstance(value, str) or not value.strip()
            for key, value in source_health_by_id.items()
        )
    ):
        raise GFIMACError("source_health_by_id_must_map_source_ids_to_states")
    rows = tuple(records)
    counts: dict[str, int] = {}
    for row in rows:
        row.validate()
        counts[row.record_id] = counts.get(row.record_id, 0) + 1
    duplicate_ids = {record_id for record_id, count in counts.items() if count > 1}
    assessed: list[tuple[DataRecord, DataStatus]] = []
    rejected: list[str] = sorted(duplicate_ids)
    for row in rows:
        if row.record_id in duplicate_ids:
            continue
        policy = policies.get(row.category)
        if policy is None:
            rejected.append(row.record_id)
            continue
        if source_registry is None:
            status = DataStatus.UNVERIFIED
        else:
            try:
                source = source_registry.get(row.source_id)
            except GFIMACError:
                status = DataStatus.UNVERIFIED
            else:
                health_state = source_health_by_id.get(row.source_id) if source_health_by_id is not None else None
                status = assess_record(
                    row, policy=policy, as_of_utc=as_of_utc, source=source,
                    source_health_state=health_state,
                    require_source_health=require_source_health,
                )
        assessed.append((row, status))
        if status in (DataStatus.INVALID, DataStatus.STALE, DataStatus.INCOMPLETE, DataStatus.UNVERIFIED, DataStatus.CONFLICTED):
            rejected.append(row.record_id)

    groups: dict[tuple[str, str, str, str, str], list[DataRecord]] = {}
    for row, status in assessed:
        if status not in (DataStatus.VALID, DataStatus.VALID_WITH_WARNING):
            continue
        key = (row.symbol, row.asset_class, row.category, row.unit, row.market_scope)
        groups.setdefault(key, []).append(row)

    conflicts: list[EvidenceConflict] = []
    conflict_ids: set[str] = set()
    tolerances = conflict_tolerance or {}
    time_tolerances = time_tolerance_seconds or {}
    for category, tolerance in tolerances.items():
        if (not isinstance(category, str) or not category.strip()
                or isinstance(tolerance, bool) or not isinstance(tolerance, (int, float))
                or not math.isfinite(float(tolerance)) or tolerance < 0):
            raise GFIMACError("conflict_tolerance_invalid")
    for category, tolerance in time_tolerances.items():
        if (not isinstance(category, str) or not category.strip()
                or isinstance(tolerance, bool) or not isinstance(tolerance, int)
                or tolerance < 0):
            raise GFIMACError("time_tolerance_seconds_invalid")

    for key, group in groups.items():
        value_tolerance = tolerances.get(key[2], 0.0)
        time_tolerance = time_tolerances.get(key[2], 0)
        ordered = sorted(group, key=lambda row: (_utc(row.event_time_utc, "event_time_utc"), row.source_id, row.record_id))
        divergent_pairs: list[tuple[DataRecord, DataRecord]] = []
        for index, left in enumerate(ordered):
            left_time = _utc(left.event_time_utc, "event_time_utc")
            for right in ordered[index + 1:]:
                right_time = _utc(right.event_time_utc, "event_time_utc")
                if (right_time - left_time).total_seconds() > time_tolerance:
                    break
                if left.source_id == right.source_id:
                    continue
                left_value, right_value = left.value, right.value
                if (isinstance(left_value, (int, float)) and not isinstance(left_value, bool)
                        and isinstance(right_value, (int, float)) and not isinstance(right_value, bool)):
                    scale = max(abs(float(left_value)), abs(float(right_value)))
                    divergent = abs(float(left_value) - float(right_value)) > max(scale * float(value_tolerance), 1e-12)
                else:
                    divergent = _canonical(left_value) != _canonical(right_value)
                if divergent:
                    divergent_pairs.append((left, right))
        if divergent_pairs:
            pair_rows = {row.record_id: row for pair in divergent_pairs for row in pair}
            conflict_rows = sorted(pair_rows.values(), key=lambda row: (row.source_id, row.record_id))
            ids = tuple(sorted(row.record_id for row in conflict_rows))
            conflict_ids.update(ids)
            conflict_time = min(_utc(row.event_time_utc, "event_time_utc") for row in conflict_rows).isoformat()
            conflict_key = "|".join(key) + "|" + conflict_time
            conflicts.append(EvidenceConflict(conflict_key, ids, tuple(sorted({r.source_id for r in conflict_rows})), tuple(sorted({_canonical(r.value) for r in conflict_rows})), "WAIT_REVIEW_REQUIRED"))

    accepted = sorted(row.record_id for row, status in assessed if status in (DataStatus.VALID, DataStatus.VALID_WITH_WARNING) and row.record_id not in conflict_ids)
    warnings = sorted(row.record_id for row, status in assessed if status is DataStatus.VALID_WITH_WARNING)
    rejected.extend(sorted(conflict_ids))
    rejected = sorted(set(rejected))
    payload = {
        "accepted": accepted, "warnings": warnings, "rejected": rejected,
        "conflicts": [{"key": c.conflict_key, "ids": c.record_ids, "sources": c.source_ids, "values": c.values} for c in conflicts],
        "as_of_utc": as_of_utc,
    }
    status = "CONFLICTED" if conflicts else ("INSUFFICIENT_DATA" if not accepted else "VALID_WITH_WARNINGS" if warnings else "VALID")
    return FusionResult(tuple(accepted), tuple(warnings), tuple(rejected), tuple(conflicts), status, hashlib.sha256(_canonical(payload).encode()).hexdigest())


def validate_domain_registry() -> None:
    ids = [domain.domain_id for domain in DOMAINS]
    if len(DOMAINS) != 20 or len(ids) != len(set(ids)):
        raise GFIMACError("gfimac_domain_registry_must_have_exactly_20_unique_domains")
    for domain in DOMAINS:
        if not domain.canonical_owner or not domain.required_evidence or not domain.hard_stops:
            raise GFIMACError(f"incomplete_domain_contract:{domain.domain_id}")


validate_domain_registry()

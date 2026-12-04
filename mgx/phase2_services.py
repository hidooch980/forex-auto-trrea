"""MGX Phase 2 offline financial-control services.

Pure deterministic research services only: no market feeds, broker access,
custody, payment rails, account connections, order routing or live trading.
All calculations are scenario/record outputs, not investment recommendations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from math import isfinite
from typing import Iterable, Mapping


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty ISO-8601 UTC string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("timestamp must be UTC")
    return parsed.astimezone(timezone.utc)


def _finite(name: str, value: float, *, minimum: float | None = None,
            strictly_positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
        raise ValueError(f"{name} must be finite numeric")
    result = float(value)
    if strictly_positive and result <= 0:
        raise ValueError(f"{name} must be positive")
    if minimum is not None and result < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return result


def _canonical_hash(payload: Mapping) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class AssetStatus(str, Enum):
    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    ACTIVE = "ACTIVE"
    QUARANTINED = "QUARANTINED"
    RETIRED = "RETIRED"


@dataclass(frozen=True)
class AssetLifecycleRecord:
    asset_id: str
    symbol: str
    instrument_type: str
    venue: str
    source_ids: tuple[str, ...]
    as_of_utc: str
    status: AssetStatus = AssetStatus.DRAFT


@dataclass(frozen=True)
class AssetLifecycleEvent:
    sequence: int
    event_id: str
    asset_id: str
    from_status: str | None
    to_status: str
    occurred_at_utc: str
    reason: str
    previous_hash: str
    event_hash: str


class AssetLifecycleRegistry:
    """Append-only asset state transitions with explicit activation evidence."""
    def __init__(self) -> None:
        self._records: dict[str, AssetLifecycleRecord] = {}
        self._events: list[AssetLifecycleEvent] = []
        self._event_ids: set[str] = set()

    @property
    def records(self) -> tuple[AssetLifecycleRecord, ...]:
        return tuple(self._records[key] for key in sorted(self._records))

    @property
    def events(self) -> tuple[AssetLifecycleEvent, ...]:
        return tuple(self._events)

    @property
    def head_hash(self) -> str:
        return self._events[-1].event_hash if self._events else "0" * 64

    def propose(self, record: AssetLifecycleRecord) -> AssetLifecycleRecord:
        if not isinstance(record, AssetLifecycleRecord):
            raise ValueError("record must be AssetLifecycleRecord")
        for field in ("asset_id", "symbol", "instrument_type", "venue"):
            value = getattr(record, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} is required")
        if record.status is not AssetStatus.DRAFT:
            raise ValueError("new asset proposals must start in DRAFT")
        if not isinstance(record.source_ids, tuple) or not record.source_ids or any(not isinstance(x, str) or not x.strip() for x in record.source_ids):
            raise ValueError("at least one non-empty source_id is required")
        if len(set(record.source_ids)) != len(record.source_ids):
            raise ValueError("source_ids must be unique")
        _utc(record.as_of_utc)
        key = record.asset_id.casefold()
        if key in self._records:
            raise ValueError("asset_id already exists; records cannot be overwritten")
        self._records[key] = record
        return record

    def transition(self, *, asset_id: str, event_id: str, target: AssetStatus,
                   occurred_at_utc: str, reason: str,
                   legal_review_passed: bool = False,
                   data_rights_verified: bool = False,
                   instrument_identity_verified: bool = False) -> AssetLifecycleEvent:
        key = asset_id.casefold() if isinstance(asset_id, str) else ""
        if key not in self._records:
            raise ValueError("unknown asset_id")
        if not isinstance(event_id, str) or not event_id.strip() or event_id in self._event_ids:
            raise ValueError("event_id must be unique and non-empty")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("transition reason is required")
        _utc(occurred_at_utc)
        current = self._records[key]
        allowed = {
            AssetStatus.DRAFT: {AssetStatus.UNDER_REVIEW, AssetStatus.QUARANTINED},
            AssetStatus.UNDER_REVIEW: {AssetStatus.ACTIVE, AssetStatus.QUARANTINED},
            AssetStatus.ACTIVE: {AssetStatus.QUARANTINED, AssetStatus.RETIRED},
            AssetStatus.QUARANTINED: {AssetStatus.UNDER_REVIEW, AssetStatus.RETIRED},
            AssetStatus.RETIRED: set(),
        }
        if target not in allowed[current.status]:
            raise ValueError(f"invalid asset transition: {current.status.value}->{target.value}")
        if target is AssetStatus.ACTIVE and not all(
            (legal_review_passed, data_rights_verified, instrument_identity_verified)
        ):
            raise ValueError("activation requires legal, data-rights and instrument-identity gates")
        previous_hash = self.head_hash
        payload = {
            "sequence": len(self._events) + 1, "event_id": event_id,
            "asset_id": current.asset_id, "from_status": current.status.value,
            "to_status": target.value, "occurred_at_utc": occurred_at_utc,
            "reason": reason, "previous_hash": previous_hash,
        }
        event = AssetLifecycleEvent(
            sequence=payload["sequence"], event_id=event_id, asset_id=current.asset_id,
            from_status=current.status.value, to_status=target.value,
            occurred_at_utc=occurred_at_utc, reason=reason,
            previous_hash=previous_hash, event_hash=_canonical_hash(payload),
        )
        self._events.append(event)
        self._event_ids.add(event_id)
        self._records[key] = AssetLifecycleRecord(
            asset_id=current.asset_id, symbol=current.symbol,
            instrument_type=current.instrument_type, venue=current.venue,
            source_ids=current.source_ids, as_of_utc=current.as_of_utc, status=target,
        )
        return event

    def verify_chain(self) -> bool:
        previous = "0" * 64
        for expected, event in enumerate(self._events, start=1):
            payload = {
                "sequence": event.sequence, "event_id": event.event_id,
                "asset_id": event.asset_id, "from_status": event.from_status,
                "to_status": event.to_status, "occurred_at_utc": event.occurred_at_utc,
                "reason": event.reason, "previous_hash": event.previous_hash,
            }
            if event.sequence != expected or event.previous_hash != previous:
                return False
            if _canonical_hash(payload) != event.event_hash:
                return False
            previous = event.event_hash
        return True


@dataclass(frozen=True)
class Exposure:
    asset_id: str
    market: str
    side: str
    notional: float
    stop_risk: float


@dataclass(frozen=True)
class PortfolioExposureSummary:
    gross_notional: float
    gross_long: float
    gross_short: float
    gross_stop_risk: float
    by_market: tuple[tuple[str, float], ...]
    warnings: tuple[str, ...]


def aggregate_exposures(exposures: Iterable[Exposure]) -> PortfolioExposureSummary:
    """Aggregate gross exposure; never net away offsetting long/short risk."""
    rows = tuple(exposures)
    if not rows:
        raise ValueError("at least one exposure is required")
    gross_long = gross_short = gross_risk = 0.0
    by_market: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, Exposure):
            raise ValueError("all exposures must be Exposure records")
        if not row.asset_id or not row.market or row.side not in {"long", "short"}:
            raise ValueError("exposure identity, market and side are required")
        notional = _finite("notional", row.notional, strictly_positive=True)
        risk = _finite("stop_risk", row.stop_risk, minimum=0)
        if row.side == "long":
            gross_long += notional
        else:
            gross_short += notional
        gross_risk += risk
        by_market[row.market] = by_market.get(row.market, 0.0) + risk
    warnings = ("Gross long and short exposures are reported separately; hedges are not treated as risk-free.",
                "This is an exposure summary, not an order approval or a forecast.")
    return PortfolioExposureSummary(
        gross_notional=gross_long + gross_short, gross_long=gross_long,
        gross_short=gross_short, gross_stop_risk=gross_risk,
        by_market=tuple(sorted(by_market.items())), warnings=warnings,
    )


@dataclass(frozen=True)
class ScenarioShock:
    scenario_id: str
    shocks_pct: Mapping[str, float]
    as_of_utc: str
    description: str


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: str
    pnl_by_asset: tuple[tuple[str, float], ...]
    total_pnl: float
    loss_pct_of_equity: float
    worst_asset: str
    classification: str
    warnings: tuple[str, ...]


def run_scenario(exposures: Iterable[Exposure], scenario: ScenarioShock,
                 *, equity: float) -> ScenarioResult:
    """Apply explicit user-supplied market shocks; no probabilities are inferred."""
    _finite("equity", equity, strictly_positive=True)
    _utc(scenario.as_of_utc)
    if not scenario.scenario_id or not scenario.description:
        raise ValueError("scenario_id and description are required")
    rows = tuple(exposures)
    if not rows:
        raise ValueError("scenario requires exposures")
    pnl_rows = []
    for row in rows:
        if row.market not in scenario.shocks_pct:
            raise ValueError(f"missing shock for market {row.market}")
        shock = _finite(f"shock[{row.market}]", scenario.shocks_pct[row.market])
        notional = _finite("notional", row.notional, strictly_positive=True)
        if row.side not in {"long", "short"}:
            raise ValueError("side must be long or short")
        direction = 1.0 if row.side == "long" else -1.0
        pnl_rows.append((row.asset_id, notional * shock / 100.0 * direction))
    total = sum(value for _, value in pnl_rows)
    worst = min(pnl_rows, key=lambda item: item[1])
    loss_pct = max(0.0, -total / float(equity) * 100.0)
    return ScenarioResult(
        scenario_id=scenario.scenario_id, pnl_by_asset=tuple(pnl_rows),
        total_pnl=total, loss_pct_of_equity=loss_pct,
        worst_asset=worst[0],
        classification="LOSS" if total < 0 else ("GAIN" if total > 0 else "FLAT"),
        warnings=("Deterministic shock only; no probability or forecast is implied.",
                  "Scenario output is research-only and does not change risk limits or positions."),
    )


@dataclass(frozen=True)
class LiquidityCostInput:
    order_notional: float
    visible_depth: float
    spread_bps: float
    commission_bps_round_trip: float
    slippage_bps: float
    impact_coefficient_bps: float
    max_participation_pct: float = 5.0


@dataclass(frozen=True)
class LiquidityCostEstimate:
    participation_pct: float
    spread_cost: float
    commission_cost: float
    slippage_cost: float
    impact_cost: float
    total_cost: float
    total_cost_bps: float
    status: str
    warnings: tuple[str, ...]


def estimate_execution_cost(inputs: LiquidityCostInput) -> LiquidityCostEstimate:
    """Transparent offline cost estimate; inputs must come from sourced observations."""
    notional = _finite("order_notional", inputs.order_notional, strictly_positive=True)
    depth = _finite("visible_depth", inputs.visible_depth, strictly_positive=True)
    spread = _finite("spread_bps", inputs.spread_bps, minimum=0)
    commission = _finite("commission_bps_round_trip", inputs.commission_bps_round_trip, minimum=0)
    slippage = _finite("slippage_bps", inputs.slippage_bps, minimum=0)
    coefficient = _finite("impact_coefficient_bps", inputs.impact_coefficient_bps, minimum=0)
    max_participation = _finite("max_participation_pct", inputs.max_participation_pct, strictly_positive=True)
    participation = notional / depth * 100.0
    impact_bps = coefficient * (notional / depth) ** 2
    total_bps = spread + commission + slippage + impact_bps
    costs = [notional * value / 10000.0 for value in (spread, commission, slippage, impact_bps)]
    warnings = ["Cost estimate is only as reliable as supplied spread, depth and slippage observations.",
                "Impact formula is a configurable approximation, not an execution guarantee.",
                "No broker orders are sent and no fill price is predicted."]
    if participation > max_participation:
        warnings.append("Order participation exceeds the configured research threshold.")
    return LiquidityCostEstimate(
        participation_pct=participation, spread_cost=costs[0],
        commission_cost=costs[1], slippage_cost=costs[2], impact_cost=costs[3],
        total_cost=sum(costs), total_cost_bps=total_bps,
        status="REVIEW_REQUIRED" if participation > max_participation else "ESTIMATE_ONLY",
        warnings=tuple(warnings),
    )


class ModelStatus(str, Enum):
    RESEARCH = "RESEARCH"
    VALIDATION = "VALIDATION"
    SHADOW_ONLY = "SHADOW_ONLY"
    RETIRED = "RETIRED"


@dataclass(frozen=True)
class ModelCard:
    model_id: str
    version: str
    algorithm_hash: str
    dataset_ids: tuple[str, ...]
    sample_count: int
    out_of_sample: bool
    frozen_holdout: bool
    leakage_reviewed: bool
    independent_review: bool
    calibration_error: float
    max_drawdown_pct: float
    status: ModelStatus = ModelStatus.RESEARCH


class ModelRiskRegistry:
    """Model lifecycle with independent gates; there is deliberately no LIVE status."""
    def __init__(self, *, min_sample: int = 100, max_calibration_error: float = 0.10,
                 max_drawdown_pct: float = 25.0) -> None:
        if isinstance(min_sample, bool) or not isinstance(min_sample, int) or min_sample < 1:
            raise ValueError("min_sample must be a positive integer")
        self.min_sample = min_sample
        self.max_calibration_error = _finite("max_calibration_error", max_calibration_error, minimum=0)
        self.max_drawdown_pct = _finite("max_drawdown_pct", max_drawdown_pct, minimum=0)
        if self.max_calibration_error > 1.0 or self.max_drawdown_pct > 100.0:
            raise ValueError("calibration threshold must be <= 1 and drawdown threshold <= 100 percent")
        self._models: dict[tuple[str, str], ModelCard] = {}

    @property
    def models(self) -> tuple[ModelCard, ...]:
        return tuple(self._models[key] for key in sorted(self._models))

    def register(self, card: ModelCard) -> ModelCard:
        if not isinstance(card, ModelCard) or card.status is not ModelStatus.RESEARCH:
            raise ValueError("new model cards must begin in RESEARCH")
        if not card.model_id or not card.version or not card.algorithm_hash:
            raise ValueError("model identity and algorithm hash are required")
        if (not isinstance(card.dataset_ids, tuple) or not card.dataset_ids
                or any(not isinstance(x, str) or not x.strip() for x in card.dataset_ids)
                or len(set(card.dataset_ids)) != len(card.dataset_ids)):
            raise ValueError("unique dataset provenance is required")
        if (not isinstance(card.algorithm_hash, str) or len(card.algorithm_hash) != 64
                or any(char not in "0123456789abcdef" for char in card.algorithm_hash.lower())):
            raise ValueError("algorithm_hash must be a 64-character SHA-256 hex digest")
        if isinstance(card.sample_count, bool) or not isinstance(card.sample_count, int) or card.sample_count < 0:
            raise ValueError("sample_count must be a nonnegative integer")
        calibration = _finite("calibration_error", card.calibration_error, minimum=0)
        drawdown = _finite("max_drawdown_pct", card.max_drawdown_pct, minimum=0)
        if calibration > 1.0 or drawdown > 100.0:
            raise ValueError("calibration_error must be <= 1 and max_drawdown_pct <= 100")
        key = (card.model_id, card.version)
        if key in self._models:
            raise ValueError("model version already exists")
        self._models[key] = card
        return card

    def promote_to_validation(self, model_id: str, version: str) -> ModelCard:
        key = (model_id, version)
        if key not in self._models:
            raise ValueError("unknown model version")
        card = self._models[key]
        if card.status is not ModelStatus.RESEARCH:
            raise ValueError("only RESEARCH models can enter VALIDATION")
        if not (card.sample_count >= self.min_sample and card.out_of_sample
                and card.frozen_holdout and card.leakage_reviewed):
            raise ValueError("sample, out-of-sample, frozen-holdout and leakage gates required")
        updated = ModelCard(**{**card.__dict__, "status": ModelStatus.VALIDATION})
        self._models[key] = updated
        return updated

    def approve_shadow_only(self, model_id: str, version: str) -> ModelCard:
        key = (model_id, version)
        if key not in self._models:
            raise ValueError("unknown model version")
        card = self._models[key]
        if card.status is not ModelStatus.VALIDATION:
            raise ValueError("model must pass validation stage first")
        if not card.independent_review:
            raise ValueError("independent model review is required")
        if card.calibration_error > self.max_calibration_error:
            raise ValueError("calibration error exceeds policy")
        if card.max_drawdown_pct > self.max_drawdown_pct:
            raise ValueError("drawdown exceeds policy")
        updated = ModelCard(**{**card.__dict__, "status": ModelStatus.SHADOW_ONLY})
        self._models[key] = updated
        return updated

    def retire(self, model_id: str, version: str) -> ModelCard:
        key = (model_id, version)
        if key not in self._models:
            raise ValueError("unknown model version")
        card = self._models[key]
        if card.status is ModelStatus.RETIRED:
            raise ValueError("model already retired")
        updated = ModelCard(**{**card.__dict__, "status": ModelStatus.RETIRED})
        self._models[key] = updated
        return updated


@dataclass(frozen=True)
class ResearchArtifact:
    artifact_id: str
    topic: str
    as_of_utc: str
    source_ids: tuple[str, ...]
    claims: tuple[str, ...]
    limitations: tuple[str, ...]
    content_hash: str


class ResearchLibrary:
    """Append-only, provenance-first research catalogue; no silent updates."""
    def __init__(self) -> None:
        self._items: dict[str, ResearchArtifact] = {}

    @property
    def artifacts(self) -> tuple[ResearchArtifact, ...]:
        return tuple(self._items[key] for key in sorted(self._items))

    def publish(self, *, artifact_id: str, topic: str, as_of_utc: str,
                source_ids: Iterable[str], claims: Iterable[str],
                limitations: Iterable[str]) -> ResearchArtifact:
        if not artifact_id or artifact_id in self._items:
            raise ValueError("artifact_id must be unique and non-empty")
        if not topic or not topic.strip():
            raise ValueError("topic is required")
        _utc(as_of_utc)
        if any(isinstance(value, (str, bytes)) for value in (source_ids, claims, limitations)):
            raise ValueError("source_ids, claims and limitations must be collections, not strings")
        sources, claim_rows, limit_rows = tuple(source_ids), tuple(claims), tuple(limitations)
        if not sources or any(not isinstance(x, str) or not x.strip() for x in sources):
            raise ValueError("at least one valid source_id is required")
        if len(set(sources)) != len(sources):
            raise ValueError("source_ids must be unique")
        if not claim_rows or any(not isinstance(x, str) or not x.strip() for x in claim_rows):
            raise ValueError("claims must be explicit and non-empty")
        if not limit_rows or any(not isinstance(x, str) or not x.strip() for x in limit_rows):
            raise ValueError("limitations must be explicit and non-empty")
        payload = {"artifact_id": artifact_id, "topic": topic, "as_of_utc": as_of_utc,
                   "source_ids": sources, "claims": claim_rows, "limitations": limit_rows}
        artifact = ResearchArtifact(
            artifact_id=artifact_id, topic=topic, as_of_utc=as_of_utc,
            source_ids=sources, claims=claim_rows, limitations=limit_rows,
            content_hash=_canonical_hash(payload),
        )
        self._items[artifact_id] = artifact
        return artifact

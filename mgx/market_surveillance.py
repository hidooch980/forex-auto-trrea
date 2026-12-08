"""Evidence-led market surveillance primitives for MGX.

Heuristic alerts are review leads, never findings of illegality. Reliable detection
of spoofing/layering/wash trading requires order/trade-level data and participant
linkage that ordinary OTC FX quote feeds do not expose.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from statistics import median
from typing import Iterable


class SurveillanceError(ValueError):
    """Invalid surveillance input."""


@dataclass(frozen=True)
class MarketEvent:
    event_id: str
    event_time_utc: str
    symbol: str
    venue: str
    event_type: str  # NEW, CANCEL, EXECUTION
    actor_ref: str   # pseudonymous source-provided participant reference
    order_id: str
    side: str        # BUY or SELL
    price: float
    quantity: float
    buyer_owner_ref: str | None = None
    seller_owner_ref: str | None = None
    reference_mid: float | None = None
    reference_source_id: str | None = None
    sequence_scope_id: str | None = None
    sequence_number: int | None = None

    def validate(self) -> None:
        for name in ("event_id", "symbol", "venue", "event_type", "actor_ref", "order_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 128:
                raise SurveillanceError(f"{name}_invalid")
        if self.event_type not in {"NEW", "CANCEL", "EXECUTION"}:
            raise SurveillanceError("event_type_invalid")
        if self.side not in {"BUY", "SELL"}:
            raise SurveillanceError("side_invalid")
        _parse_utc(self.event_time_utc)
        for name in ("price", "quantity"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0:
                raise SurveillanceError(f"{name}_must_be_positive_finite")
        if self.reference_mid is not None and (
            isinstance(self.reference_mid, bool) or not isinstance(self.reference_mid, (int, float))
            or not math.isfinite(float(self.reference_mid)) or self.reference_mid <= 0
        ):
            raise SurveillanceError("reference_mid_invalid")
        if self.reference_mid is not None and (
            not isinstance(self.reference_source_id, str) or not self.reference_source_id.strip()
            or self.reference_source_id == self.venue
        ):
            raise SurveillanceError("independent_reference_source_required")
        if (self.sequence_scope_id is None) != (self.sequence_number is None):
            raise SurveillanceError("sequence_scope_and_number_must_be_paired")
        if self.sequence_scope_id is not None and (
            not isinstance(self.sequence_scope_id, str)
            or not self.sequence_scope_id.strip() or len(self.sequence_scope_id) > 128
        ):
            raise SurveillanceError("sequence_scope_id_invalid")
        if self.sequence_number is not None and (
            isinstance(self.sequence_number, bool)
            or not isinstance(self.sequence_number, int) or self.sequence_number < 0
        ):
            raise SurveillanceError("sequence_number_invalid")
        if self.event_type == "EXECUTION" and (
            not self.buyer_owner_ref or not self.seller_owner_ref
        ):
            raise SurveillanceError("execution_owner_linkage_required")


@dataclass(frozen=True)
class SurveillancePolicy:
    min_orders_for_cancel_ratio: int = 20
    cancel_ratio_threshold: float = 0.90
    rapid_cancel_window_seconds: int = 5
    rapid_cancel_min_orders: int = 3
    off_market_threshold_bps: float = 25.0
    burst_window_seconds: int = 1
    burst_event_threshold: int = 50

    def validate(self) -> None:
        if isinstance(self.min_orders_for_cancel_ratio, bool) or not isinstance(self.min_orders_for_cancel_ratio, int) or not 2 <= self.min_orders_for_cancel_ratio <= 100000:
            raise SurveillanceError("min_orders_for_cancel_ratio_out_of_range")
        if isinstance(self.cancel_ratio_threshold, bool) or not isinstance(self.cancel_ratio_threshold, (int, float)) or not math.isfinite(float(self.cancel_ratio_threshold)) or not 0.5 <= self.cancel_ratio_threshold <= 1:
            raise SurveillanceError("cancel_ratio_threshold_out_of_range")
        if isinstance(self.rapid_cancel_window_seconds, bool) or not isinstance(self.rapid_cancel_window_seconds, int) or not 1 <= self.rapid_cancel_window_seconds <= 60:
            raise SurveillanceError("rapid_cancel_window_out_of_range")
        if isinstance(self.rapid_cancel_min_orders, bool) or not isinstance(self.rapid_cancel_min_orders, int) or not 2 <= self.rapid_cancel_min_orders <= 1000:
            raise SurveillanceError("rapid_cancel_min_orders_out_of_range")
        if isinstance(self.off_market_threshold_bps, bool) or not isinstance(self.off_market_threshold_bps, (int, float)) or not math.isfinite(float(self.off_market_threshold_bps)) or not 1 <= self.off_market_threshold_bps <= 10000:
            raise SurveillanceError("off_market_threshold_bps_out_of_range")
        if isinstance(self.burst_window_seconds, bool) or not isinstance(self.burst_window_seconds, int) or not 1 <= self.burst_window_seconds <= 10:
            raise SurveillanceError("burst_window_out_of_range")
        if isinstance(self.burst_event_threshold, bool) or not isinstance(self.burst_event_threshold, int) or not 2 <= self.burst_event_threshold <= 1000000:
            raise SurveillanceError("burst_event_threshold_out_of_range")


def _parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise SurveillanceError("timestamp_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SurveillanceError("timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise SurveillanceError("timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _alert(code: str, severity: str, events: list[str], explanation: str,
           data_requirement: str) -> dict:
    return {
        "alert_code": code,
        "severity": severity,
        "disposition": "REVIEW_REQUIRED",
        "event_ids": sorted(set(events)),
        "explanation": explanation,
        "data_requirement": data_requirement,
        "legal_conclusion": False,
    }


def scan_market_events(
    events: Iterable[MarketEvent], *, policy: SurveillancePolicy | None = None,
    order_book_complete: bool = False,
) -> dict:
    """Scan supplied order/trade events for explainable review indicators."""
    policy = policy or SurveillancePolicy()
    policy.validate()
    if not isinstance(order_book_complete, bool):
        raise SurveillanceError("order_book_complete_must_be_boolean")
    rows = list(events)
    if len(rows) > 100000:
        raise SurveillanceError("event_batch_limit_exceeded")
    if not rows:
        return {
            "status": "DATA_INSUFFICIENT",
            "alerts": [],
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
            "limitations": ["No order/trade event data supplied; suspicious-order patterns cannot be assessed."],
        }
    seen: set[str] = set()
    parsed: list[tuple[MarketEvent, datetime]] = []
    for row in rows:
        if not isinstance(row, MarketEvent):
            raise SurveillanceError("market_event_type_required")
        row.validate()
        if row.event_id in seen:
            raise SurveillanceError("duplicate_event_id")
        seen.add(row.event_id)
        parsed.append((row, _parse_utc(row.event_time_utc)))
    parsed.sort(key=lambda item: item[1])
    alerts: list[dict] = []

    # A complete-book assertion is not accepted without channel sequence evidence.
    # Sequence gaps or duplicate sequence numbers make the capture unobservable.
    if order_book_complete:
        sequence_groups: dict[tuple[str, str], list[tuple[int, datetime]]] = {}
        for row, stamp in parsed:
            if row.sequence_scope_id is None or row.sequence_number is None:
                return {
                    "status": "DATA_INSUFFICIENT", "alerts": [],
                    "events_scanned": len(parsed), "order_book_complete": False,
                    "trade_signal": "NO_TRADE", "execution_allowed": False,
                    "limitations": ["Complete order-book review requires venue sequence scope and sequence number on every event."],
                }
            sequence_groups.setdefault((row.venue, row.sequence_scope_id), []).append((row.sequence_number, stamp))
        for scope, sequence_rows in sequence_groups.items():
            ordered = sorted(sequence_rows, key=lambda item: item[0])
            numbers = [item[0] for item in ordered]
            timestamps = [item[1] for item in ordered]
            if (len(set(numbers)) != len(numbers)
                    or numbers != list(range(numbers[0], numbers[-1] + 1))
                    or any(later < earlier for earlier, later in zip(timestamps, timestamps[1:]))):
                return {
                    "status": "DATA_INSUFFICIENT", "alerts": [],
                    "events_scanned": len(parsed), "order_book_complete": False,
                    "trade_signal": "NO_TRADE", "execution_allowed": False,
                    "limitations": [f"Venue sequence gap, duplicate or timestamp-order conflict detected for {scope[0]} / {scope[1]}."],
                }

    # Keep participant/order statistics isolated by venue as well as symbol.
    grouped: dict[tuple[str, str, str], list[MarketEvent]] = {}
    for row, _ in parsed:
        grouped.setdefault((row.venue, row.symbol, row.actor_ref), []).append(row)
    for (venue, symbol, actor), group in grouped.items():
        new_sequence_by_order: dict[str, int] = {}
        for event in group:
            if event.event_type == "NEW" and event.sequence_number is not None:
                new_sequence_by_order.setdefault(event.order_id, event.sequence_number)
        new_order_ids = set(new_sequence_by_order)
        matched_cancel_ids = {
            event.order_id for event in group
            if event.event_type == "CANCEL"
            and event.order_id in new_sequence_by_order
            and event.sequence_number is not None
            and event.sequence_number > new_sequence_by_order[event.order_id]
        }
        new_count = len(new_order_ids)
        cancel_count = len(matched_cancel_ids)
        ratio = cancel_count / new_count if new_count else 0.0
        if (order_book_complete and new_count >= policy.min_orders_for_cancel_ratio
                and ratio >= policy.cancel_ratio_threshold):
            alerts.append(_alert(
                "HIGH_CANCEL_TO_NEW_RATIO", "MEDIUM",
                [x.event_id for x in group if x.event_type in {"NEW", "CANCEL"}],
                f"{venue} / {symbol}: actor {actor} cancelled {cancel_count} of {new_count} distinct observed orders (ratio {ratio:.3f}).",
                "Complete venue order lifecycle including amendments, cancels and executions.",
            ))

    # Rapid multi-level cancellations without execution in the same orders.
    by_order: dict[tuple[str, str, str, str], list[tuple[MarketEvent, datetime]]] = {}
    for row, stamp in parsed:
        by_order.setdefault((row.venue, row.symbol, row.actor_ref, row.order_id), []).append((row, stamp))
    cancelled: list[tuple[MarketEvent, datetime]] = []
    for sequence in by_order.values():
        new = next(((event, stamp) for event, stamp in sequence if event.event_type == "NEW"), None)
        cancel = next(((event, stamp) for event, stamp in sequence if event.event_type == "CANCEL"), None)
        executed = any(event.event_type == "EXECUTION" for event, _ in sequence)
        if (new and cancel and not executed and new[0].actor_ref == cancel[0].actor_ref
                and new[0].side == cancel[0].side
                and timedelta(0) <= cancel[1] - new[1] <= timedelta(seconds=policy.rapid_cancel_window_seconds)):
            cancelled.append((new[0], cancel[1]))
    for venue, symbol, actor in grouped:
        matching = sorted(
            ((event, stamp) for event, stamp in cancelled
             if event.venue == venue and event.symbol == symbol and event.actor_ref == actor),
            key=lambda item: item[1],
        )
        # Require distinct price levels to be cancelled within one short window;
        # separate harmless events spread across a session are not a rapid pattern.
        left = 0
        for right, (_, stamp) in enumerate(matching):
            while left <= right and stamp - matching[left][1] > timedelta(seconds=policy.rapid_cancel_window_seconds):
                left += 1
            window = matching[left:right + 1]
            if (order_book_complete
                    and len({event.price for event, _ in window}) >= policy.rapid_cancel_min_orders):
                alerts.append(_alert(
                    "RAPID_MULTI_LEVEL_CANCELS", "HIGH",
                    [event.event_id for event, _ in window],
                    f"{venue} / {symbol}: actor {actor} rapidly cancelled multiple unfilled price levels; this can be consistent with layering but is not proof of spoofing.",
                    "Complete order IDs, lifecycle events, venue sequence numbers and execution linkage.",
                ))
                break

    # Self-match/wash-trade indicator requires beneficial-owner linkage from a
    # trustworthy venue or compliance source; matching account labels alone
    # must not be treated as proof of common ownership.
    for row, _ in parsed:
        if (row.event_type == "EXECUTION" and row.buyer_owner_ref
                and row.buyer_owner_ref == row.seller_owner_ref):
            alerts.append(_alert(
                "SAME_BENEFICIAL_OWNER_EXECUTION", "HIGH", [row.event_id],
                "Execution is reported with the same beneficial-owner reference on both sides; verify ownership linkage, venue rules and permitted exceptions.",
                "Authoritative beneficial-owner mapping and venue trade reconstruction.",
            ))

    for row, _ in parsed:
        if row.event_type == "EXECUTION" and row.reference_mid:
            deviation_bps = abs(row.price - row.reference_mid) / row.reference_mid * 10000
            if deviation_bps >= policy.off_market_threshold_bps:
                alerts.append(_alert(
                    "OFF_MARKET_EXECUTION_PRICE", "MEDIUM", [row.event_id],
                    f"Execution deviates {deviation_bps:.1f} bps from the supplied independent reference midpoint.",
                    "Synchronized independent reference prices, venue timestamps, spread and market conditions.",
                ))

    # Event bursts are measured per venue; unrelated venues must not be pooled.
    by_venue: dict[str, list[tuple[MarketEvent, datetime]]] = {}
    for item in parsed:
        by_venue.setdefault(item[0].venue, []).append(item)
    for venue, venue_rows in by_venue.items():
        left = 0
        for right, (_, stamp) in enumerate(venue_rows):
            while left <= right and stamp - venue_rows[left][1] > timedelta(seconds=policy.burst_window_seconds):
                left += 1
            if right - left + 1 >= policy.burst_event_threshold:
                window = venue_rows[left:right + 1]
                alerts.append(_alert(
                    "ABNORMAL_ORDER_EVENT_BURST", "LOW",
                    [event.event_id for event, _ in window],
                    f"{venue}: unusually dense order-event activity; may reflect algorithmic activity, venue conditions or a feed duplication issue.",
                    "Venue sequence numbers, complete event capture and feed-duplication controls.",
                ))
                break
    return {
        "status": "REVIEW_ALERTS" if alerts else ("NO_PATTERN_FLAGGED" if order_book_complete else "PARTIAL_DATA_NO_PATTERN_FLAGGED"),
        "alerts": alerts,
        "events_scanned": len(parsed),
        "order_book_complete": bool(order_book_complete),
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "Alerts are heuristic review leads, not findings of misconduct or legal conclusions.",
            "OTC FX is fragmented; one broker's quotes or trades do not represent the whole interbank market.",
            "Spoofing/layering detection requires complete order lifecycle and venue sequence data.",
            "No participant identity is inferred; actor and owner references must be supplied by an authorized source.",
        ],
    }


def robust_price_volume_anomaly(
    observations: Iterable[tuple[float, float]], *, minimum_samples: int = 20,
    z_threshold: float = 6.0,
) -> dict:
    """Flag robust price/volume outliers only; does not attribute misconduct."""
    values = list(observations)
    if (isinstance(minimum_samples, bool) or not isinstance(minimum_samples, int)
            or minimum_samples < 5):
        raise SurveillanceError("minimum_samples_must_be_at_least_5")
    if (isinstance(z_threshold, bool) or not isinstance(z_threshold, (int, float))
            or not math.isfinite(float(z_threshold)) or z_threshold < 1):
        raise SurveillanceError("z_threshold_must_be_finite_and_at_least_1")
    if len(values) < minimum_samples:
        return {"status": "DATA_INSUFFICIENT", "anomaly": None, "trade_signal": "NO_TRADE"}
    returns, volumes = [], []
    for price_return, volume in values:
        if (isinstance(price_return, bool) or not isinstance(price_return, (int, float))
                or not math.isfinite(float(price_return))
                or isinstance(volume, bool) or not isinstance(volume, (int, float))
                or not math.isfinite(float(volume)) or volume < 0):
            raise SurveillanceError("price_volume_observation_invalid")
        returns.append(float(price_return))
        volumes.append(float(volume))
    med_r, med_v = median(returns), median(volumes)
    mad_r = median([abs(x - med_r) for x in returns])
    mad_v = median([abs(x - med_v) for x in volumes])
    last_r, last_v = returns[-1], volumes[-1]
    rz = 0.6745 * (last_r - med_r) / mad_r if mad_r else (0.0 if last_r == med_r else math.inf)
    vz = 0.6745 * (last_v - med_v) / mad_v if mad_v else (0.0 if last_v == med_v else math.inf)
    anomaly = abs(rz) >= z_threshold or abs(vz) >= z_threshold
    return {
        "status": "MARKET_ANOMALY_REVIEW" if anomaly else "NO_PRICE_VOLUME_OUTLIER",
        "anomaly": anomaly,
        "robust_return_z": None if not math.isfinite(rz) else round(rz, 4),
        "robust_volume_z": None if not math.isfinite(vz) else round(vz, 4),
        "attribution": "NONE",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": ["A price/volume outlier is not evidence of manipulation and does not identify a trader."],
    }


# Public CFTC Traders in Financial Futures report categories. These are
# aggregated position classes, not named banks or individual traders.
COT_FINANCIAL_CATEGORIES = frozenset({
    "DEALER_INTERMEDIARY",
    "ASSET_MANAGER_INSTITUTIONAL",
    "LEVERAGED_FUNDS",
    "OTHER_REPORTABLE",
    "NONREPORTABLE",
})


@dataclass(frozen=True)
class InstitutionalPositionSnapshot:
    market: str
    report_date: str
    category: str
    long_contracts: int
    short_contracts: int
    spreading_contracts: int
    open_interest: int
    source_id: str

    def validate(self) -> None:
        for name in ("market", "category", "source_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SurveillanceError(f"{name}_required")
        if not isinstance(self.report_date, str):
            raise SurveillanceError("report_date_must_be_iso_date")
        _parse_utc(self.report_date + "T00:00:00Z")
        if self.category not in COT_FINANCIAL_CATEGORIES:
            raise SurveillanceError("cot_category_unknown")
        for name in ("long_contracts", "short_contracts", "spreading_contracts", "open_interest"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise SurveillanceError(f"{name}_must_be_nonnegative_integer")
        if self.open_interest == 0:
            raise SurveillanceError("open_interest_must_be_positive")
        if max(self.long_contracts, self.short_contracts, self.spreading_contracts) > self.open_interest:
            raise SurveillanceError("position_exceeds_open_interest")


def compare_institutional_positions(
    current: InstitutionalPositionSnapshot, previous: InstitutionalPositionSnapshot
) -> dict:
    """Compare two official aggregated positioning snapshots; no bank identity inference."""
    current.validate()
    previous.validate()
    if current.market != previous.market or current.category != previous.category:
        raise SurveillanceError("position_snapshots_scope_mismatch")
    if current.source_id != previous.source_id:
        raise SurveillanceError("position_snapshots_source_mismatch")
    if current.report_date <= previous.report_date:
        raise SurveillanceError("position_report_dates_not_increasing")
    net_now = current.long_contracts - current.short_contracts
    net_before = previous.long_contracts - previous.short_contracts
    return {
        "market": current.market,
        "category": current.category,
        "current_report_date": current.report_date,
        "previous_report_date": previous.report_date,
        "net_position_contracts": net_now,
        "net_change_contracts": net_now - net_before,
        "net_as_pct_open_interest": round(net_now / current.open_interest * 100, 4),
        "source_id": current.source_id,
        "interpretation": "AGGREGATED_POSITIONING_CONTEXT_NOT_A_TRADE_SIGNAL",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "CFTC COT is periodic aggregated futures/options positioning, not real-time spot FX flow.",
            "Dealer/intermediary is an aggregate category; it does not identify any specific bank.",
            "Use report publication/position dates correctly and do not forward-fill as live positioning.",
        ],
    }


def surveillance_research_gate(report: dict) -> dict:
    """Fail-closed MIEDS handoff; this is never an execution authorization."""
    if not isinstance(report, dict):
        raise SurveillanceError("surveillance_report_must_be_object")
    status = report.get("status")
    alerts = report.get("alerts")
    if not isinstance(alerts, list):
        raise SurveillanceError("surveillance_alerts_must_be_list")
    if status == "DATA_INSUFFICIENT":
        disposition = "WAIT_DATA_INSUFFICIENT"
    elif alerts:
        disposition = "WAIT_REVIEW_REQUIRED"
    elif report.get("order_book_complete") is not True:
        disposition = "NOT_OBSERVABLE"
    elif status == "NO_PATTERN_FLAGGED":
        disposition = "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
    else:
        disposition = "WAIT_UNRECOGNIZED_SURVEILLANCE_STATE"
    return {
        "disposition": disposition,
        "review_required": disposition not in {"RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"},
        "execution_allowed": False,
        "trade_signal": "NO_TRADE",
        "source_report_status": status,
        "alert_count": len(alerts),
        "note": "No-pattern-flagged is not proof of clean conduct and never grants execution permission.",
    }


@dataclass(frozen=True)
class StrategyStyleProfile:
    profile_id: str
    style: str
    hypothesis: str
    instruments: tuple[str, ...]
    horizons: tuple[str, ...]
    required_data: tuple[str, ...]
    failure_regimes: tuple[str, ...]
    source_references: tuple[str, ...]
    evidence_class: str
    validation_status: str

    def validate(self) -> None:
        allowed_styles = {
            "MACRO_DISCRETIONARY", "TREND_MOMENTUM_CTA", "CARRY_VALUE",
            "MEAN_REVERSION", "EVENT_DRIVEN", "SYSTEMATIC_MULTI_FACTOR",
            "LIQUIDITY_MICROSTRUCTURE", "PORTFOLIO_RELATIVE_VALUE",
        }
        if self.style not in allowed_styles:
            raise SurveillanceError("strategy_style_unknown")
        for name in ("profile_id", "hypothesis"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SurveillanceError(f"{name}_required")
        for name in ("instruments", "horizons", "required_data", "failure_regimes", "source_references"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or not value or any(not isinstance(item, str) or not item.strip() for item in value):
                raise SurveillanceError(f"{name}_must_be_nonempty_tuple")
        if self.evidence_class not in {"PRIMARY_PUBLIC", "REGULATORY", "PEER_REVIEWED", "SECONDARY_ATTRIBUTED"}:
            raise SurveillanceError("strategy_evidence_class_invalid")
        if self.validation_status not in {"HYPOTHESIS", "RESEARCHED", "OOS_VALIDATED", "REJECTED"}:
            raise SurveillanceError("strategy_validation_status_invalid")
        if self.validation_status == "OOS_VALIDATED" and self.evidence_class == "SECONDARY_ATTRIBUTED":
            raise SurveillanceError("secondary_attribution_cannot_validate_strategy")


@dataclass(frozen=True)
class BankParticipationSnapshot:
    """CFTC Bank Participation Report: aggregate bank groups, never named banks."""
    market: str
    report_date: str
    bank_group: str  # US_BANKS or NON_US_BANKS
    long_contracts: int
    short_contracts: int
    spreading_contracts: int
    open_interest: int
    source_id: str

    def validate(self) -> None:
        for name in ("market", "bank_group", "source_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SurveillanceError(f"{name}_required")
        if self.bank_group not in {"US_BANKS", "NON_US_BANKS"}:
            raise SurveillanceError("bank_group_unknown")
        if not isinstance(self.report_date, str):
            raise SurveillanceError("report_date_must_be_iso_date")
        _parse_utc(self.report_date + "T00:00:00Z")
        for name in ("long_contracts", "short_contracts", "spreading_contracts", "open_interest"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise SurveillanceError(f"{name}_must_be_nonnegative_integer")
        if self.open_interest <= 0 or max(self.long_contracts, self.short_contracts, self.spreading_contracts) > self.open_interest:
            raise SurveillanceError("bank_position_exceeds_open_interest")


def compare_bank_participation(
    current: BankParticipationSnapshot, previous: BankParticipationSnapshot
) -> dict:
    """Compare monthly CFTC bank-group aggregates; cannot identify a bank or OTC spot flow."""
    current.validate()
    previous.validate()
    if current.market != previous.market or current.bank_group != previous.bank_group:
        raise SurveillanceError("bank_position_snapshots_scope_mismatch")
    if current.source_id != previous.source_id:
        raise SurveillanceError("bank_position_snapshots_source_mismatch")
    if current.report_date <= previous.report_date:
        raise SurveillanceError("bank_report_dates_not_increasing")
    net_now = current.long_contracts - current.short_contracts
    net_before = previous.long_contracts - previous.short_contracts
    return {
        "market": current.market,
        "bank_group": current.bank_group,
        "current_report_date": current.report_date,
        "previous_report_date": previous.report_date,
        "net_position_contracts": net_now,
        "net_change_contracts": net_now - net_before,
        "net_as_pct_open_interest": round(net_now / current.open_interest * 100, 4),
        "source_id": current.source_id,
        "interpretation": "MONTHLY_AGGREGATED_BANK_FUTURES_POSITIONING_NOT_NAMED_BANK_FLOW",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
        "limitations": [
            "CFTC Bank Participation is monthly aggregate bank positioning in reportable futures markets.",
            "It does not identify individual banks, customer flow, or current OTC spot FX trades.",
            "Do not forward-fill a monthly observation as a live signal.",
        ],
    }

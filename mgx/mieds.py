"""MGX Market Intelligence & Entry Discovery System (MIEDS).

Deterministic, provider-neutral research contracts. This module does not fetch
market data, invent missing prices, place orders, or grant execution authority.
Existing ingestion, quality, geometry, risk, broker and OMNIBRAIN modules remain
the canonical domain implementations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from typing import Iterable, Mapping


class MIEDSError(ValueError):
    """Invalid MIEDS input or lifecycle transition."""


class DataVerdict(str, Enum):
    PASS = "PASS"
    REVIEW = "REVIEW"
    REJECT = "REJECT"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class MarketKind(str, Enum):
    SPOT_FX = "SPOT_FX"
    FUTURES = "FUTURES"
    CFD = "CFD"
    EXCHANGE_SPOT = "EXCHANGE_SPOT"
    OTHER = "OTHER"


class SetupState(str, Enum):
    DISCOVERED = "DISCOVERED"
    DATA_VALIDATED = "DATA_VALIDATED"
    ANALYZING = "ANALYZING"
    SETUP_FORMING = "SETUP_FORMING"
    WAITING_FOR_TRIGGER = "WAITING_FOR_TRIGGER"
    ENTRY_CONFIRMED = "ENTRY_CONFIRMED"
    RISK_APPROVED = "RISK_APPROVED"
    READY_FOR_EXECUTION = "READY_FOR_EXECUTION"
    EXECUTED = "EXECUTED"
    EXPIRED = "EXPIRED"
    INVALIDATED = "INVALIDATED"
    REJECTED = "REJECTED"


class FinalDecision(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    WAIT = "WAIT"
    REJECT = "REJECT"
    NO_TRADE = "NO_TRADE"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    RULE_UNVERIFIED = "RULE_UNVERIFIED"


@dataclass(frozen=True)
class SourceStamp:
    source_id: str
    source_version: str
    generated_at_utc: str
    received_at_utc: str
    rights_basis: str
    provider_market: MarketKind


@dataclass(frozen=True)
class QuoteObservation:
    instrument_id: str
    market_kind: MarketKind
    contract_spec_id: str
    source: SourceStamp
    bid: float
    ask: float
    quality: DataVerdict
    complete: bool = True


@dataclass(frozen=True)
class MarketFeedContract:
    canonical_instrument_id: str
    market_kind: MarketKind
    contract_spec_id: str
    source_version: str
    rights_basis: str


@dataclass(frozen=True)
class JournalQuoteLoadResult:
    quotes: tuple[QuoteObservation, ...]
    rows_skipped: int
    skip_reasons: tuple[str, ...]
    last_sequence: int


@dataclass(frozen=True)
class QuoteComparison:
    instrument_id: str
    comparable: bool
    verdict: DataVerdict
    reference_source_id: str | None
    bid_range: tuple[float, float] | None
    ask_range: tuple[float, float] | None
    max_mid_deviation_bps: float | None
    source_ids: tuple[str, ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    category: str
    statement: str
    source_ids: tuple[str, ...]
    observed_at_utc: str
    timeframe: str | None
    verdict: DataVerdict
    is_counter_evidence: bool = False


@dataclass(frozen=True)
class EntryMap:
    side: str
    entry_low: float
    entry_high: float
    ideal_entry: float
    trigger_price: float
    stop_loss: float
    take_profits: tuple[float, ...]
    transaction_cost_price: float
    setup_expires_at_utc: str
    risk_reward: tuple[float, ...]


@dataclass(frozen=True)
class OpportunityScore:
    score: float | None
    status: str
    missing_dimensions: tuple[str, ...]


@dataclass(frozen=True)
class Opportunity:
    opportunity_id: str
    instrument_id: str
    market_kind: MarketKind
    direction: str
    strategy_id: str
    setup_type: str
    as_of_utc: str
    data_verdict: DataVerdict
    entry_map: EntryMap | None
    score: OpportunityScore
    supporting_evidence: tuple[Evidence, ...]
    contradictory_evidence: tuple[Evidence, ...]
    invalidation_conditions: tuple[str, ...]
    higher_timeframe_bias: str
    entry_timeframe: str
    news_risk: str
    execution_quality: str
    risk_gate: str
    prop_gate: str


@dataclass(frozen=True)
class OpportunityScanItem:
    opportunity_id: str
    disposition: str
    reason: str
    score: float | None


@dataclass(frozen=True)
class OpportunityScanReport:
    best_opportunities: tuple[OpportunityScanItem, ...]
    high_quality_setups: tuple[OpportunityScanItem, ...]
    developing_setups: tuple[OpportunityScanItem, ...]
    waiting_for_confirmation: tuple[OpportunityScanItem, ...]
    rejected_opportunities: tuple[OpportunityScanItem, ...]
    no_trade_candidates: tuple[OpportunityScanItem, ...]


@dataclass(frozen=True)
class LifecycleEvent:
    opportunity_id: str
    previous_state: SetupState | None
    new_state: SetupState
    occurred_at_utc: str
    reason: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CouncilSeat:
    seat_id: str
    mandate: str
    independent_review: bool = False


DATA_COLLECTOR_DOMAINS = (
    "price", "ohlc_candles", "ticks", "spread", "volume", "sessions",
    "economic_calendar", "central_banks", "fundamentals", "currency_strength",
    "correlation", "volatility", "broker_feed", "historical_market_data", "news",
)

ENTRY_PATTERNS = (
    "BREAKOUT", "BREAKOUT_RETEST", "PULLBACK", "TREND_CONTINUATION",
    "REVERSAL", "LIQUIDITY_SWEEP_REVERSAL", "ORDER_BLOCK", "FAIR_VALUE_GAP",
    "SUPPORT_RESISTANCE_REJECTION", "MOMENTUM", "MEAN_REVERSION",
    "RANGE_REJECTION", "MULTI_TIMEFRAME_CONFLUENCE", "VOLATILITY_EXPANSION",
)

TIMEFRAMES = ("MN1", "W1", "D1", "H4", "H1", "M30", "M15", "M5", "M1")

SUPREME_ENTRY_SEATS = tuple(
    CouncilSeat(seat, mandate, seat in {"risk_manager", "prop_compliance", "independent_contrarian"})
    for seat, mandate in (
        ("market_structure", "Market structure evidence and invalidation"),
        ("technical_analysis", "Trend, momentum and price-action evidence"),
        ("smart_money", "Order blocks, imbalances and displacement"),
        ("liquidity", "Liquidity pools, sweeps and reclaim evidence"),
        ("order_flow", "Available order-flow evidence and limitations"),
        ("fundamental", "Macro, rates and economic fundamentals"),
        ("news_intelligence", "Verified news and event risk"),
        ("multi_timeframe", "Time alignment and conflicting timeframe evidence"),
        ("quantitative", "Statistical validity and uncertainty"),
        ("volume", "Volume provenance and semantics"),
        ("broker_execution", "Broker-specific spread, costs and execution evidence"),
        ("strategy_specialist", "Setup rules and versioned strategy eligibility"),
        ("risk_manager", "Portfolio/account risk veto"),
        ("prop_compliance", "Account-specific prop rule veto"),
        ("independent_contrarian", "Independent counter-case and dissent"),
    )
)

_ALLOWED_TRANSITIONS = {
    None: {SetupState.DISCOVERED},
    SetupState.DISCOVERED: {SetupState.DATA_VALIDATED, SetupState.REJECTED, SetupState.EXPIRED},
    SetupState.DATA_VALIDATED: {SetupState.ANALYZING, SetupState.REJECTED, SetupState.EXPIRED},
    SetupState.ANALYZING: {SetupState.SETUP_FORMING, SetupState.WAITING_FOR_TRIGGER, SetupState.REJECTED, SetupState.EXPIRED},
    SetupState.SETUP_FORMING: {SetupState.WAITING_FOR_TRIGGER, SetupState.INVALIDATED, SetupState.EXPIRED, SetupState.REJECTED},
    SetupState.WAITING_FOR_TRIGGER: {SetupState.ENTRY_CONFIRMED, SetupState.INVALIDATED, SetupState.EXPIRED, SetupState.REJECTED},
    SetupState.ENTRY_CONFIRMED: {SetupState.RISK_APPROVED, SetupState.INVALIDATED, SetupState.EXPIRED, SetupState.REJECTED},
    SetupState.RISK_APPROVED: {SetupState.READY_FOR_EXECUTION, SetupState.INVALIDATED, SetupState.EXPIRED, SetupState.REJECTED},
    SetupState.READY_FOR_EXECUTION: {SetupState.EXECUTED, SetupState.INVALIDATED, SetupState.EXPIRED, SetupState.REJECTED},
    SetupState.EXECUTED: set(),
    SetupState.EXPIRED: set(),
    SetupState.INVALIDATED: set(),
    SetupState.REJECTED: set(),
}


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise MIEDSError(f"{field}_required")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise MIEDSError(f"{field}_invalid") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise MIEDSError(f"{field}_must_be_utc")
    return dt.astimezone(timezone.utc)


def _positive(value: float, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise MIEDSError(f"{field}_must_be_finite_positive")
    return float(value)


def load_quotes_from_phase3_journal(
    journal, *, feed_contracts: Mapping[str, MarketFeedContract],
    now_utc: str, max_age_seconds: int,
    after_sequence: int = 0, page_size: int = 500,
) -> JournalQuoteLoadResult:
    """Load only fresh, validated local MT5 quotes into explicit MIEDS contracts.

    The caller must provide an explicit evaluation time and freshness ceiling.
    The exact broker_server:symbol must map to a canonical instrument and
    contract. Market kind, rights basis and source version are never inferred.
    Stale, future-dated, incomplete or otherwise invalid observations are
    skipped and cannot enter the returned quote collection.
    """
    if not isinstance(after_sequence, int) or isinstance(after_sequence, bool) or after_sequence < 0:
        raise MIEDSError("after_sequence_must_be_nonnegative_integer")
    if not isinstance(page_size, int) or isinstance(page_size, bool) or not 1 <= page_size <= 1000:
        raise MIEDSError("page_size_out_of_range")
    if not feed_contracts:
        raise MIEDSError("explicit_feed_contract_mapping_required")
    now = _utc(now_utc, "now_utc")
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds < 0:
        raise MIEDSError("max_age_seconds_must_be_nonnegative_integer")
    verify = getattr(journal, "verify", None)
    if not callable(verify) or verify() is not True:
        raise MIEDSError("phase3_journal_integrity_check_failed")
    for key, contract in feed_contracts.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(contract, MarketFeedContract):
            raise MIEDSError("invalid_feed_contract_mapping")
        if (not contract.canonical_instrument_id.strip()
                or not contract.contract_spec_id.strip()
                or not contract.source_version.strip()
                or not contract.rights_basis.strip()
                or not isinstance(contract.market_kind, MarketKind)):
            raise MIEDSError("feed_contract_fields_must_be_explicit")
    quotes = []
    skipped = []
    cursor = after_sequence
    while True:
        page = journal.list_events(after_sequence=cursor, limit=page_size)
        if not page:
            break
        for event in page:
            cursor = event.sequence
            if event.event_type != "market_data_quote":
                continue
            payload = event.payload
            key = f"{payload.get('broker_server', '')}:{payload.get('symbol', '')}"
            contract = feed_contracts.get(key)
            if contract is None:
                skipped.append(f"{event.sequence}:feed_contract_mapping_missing")
                continue
            try:
                if payload.get("quality") != "VALID":
                    raise MIEDSError("ingested_quote_quality_not_valid")
                source_id = f"{payload.get('source', '')}:{payload.get('broker_server', '')}"
                if not source_id.strip(":"):
                    raise MIEDSError("ingested_quote_source_missing")
                quote = QuoteObservation(
                    instrument_id=contract.canonical_instrument_id,
                    market_kind=contract.market_kind,
                    contract_spec_id=contract.contract_spec_id,
                    source=SourceStamp(
                        source_id=source_id,
                        source_version=contract.source_version,
                        generated_at_utc=payload["source_time_utc"],
                        received_at_utc=payload["received_utc"],
                        rights_basis=contract.rights_basis,
                        provider_market=contract.market_kind,
                    ),
                    bid=payload["bid"], ask=payload["ask"],
                    quality=DataVerdict.PASS, complete=True,
                )
                verdict, reasons = validate_quote(
                    quote, now_utc=now.isoformat().replace("+00:00", "Z"),
                    max_age_seconds=max_age_seconds,
                )
                if verdict is not DataVerdict.PASS:
                    skipped.extend(f"{event.sequence}:{reason}" for reason in reasons)
                    continue
                quotes.append(quote)
            except (KeyError, TypeError, ValueError) as exc:
                skipped.append(f"{event.sequence}:invalid_ingested_quote:{type(exc).__name__}")
        if len(page) < page_size:
            break
    return JournalQuoteLoadResult(tuple(quotes), len(skipped), tuple(skipped), cursor)


def validate_quote(quote: QuoteObservation, *, now_utc: str, max_age_seconds: int) -> tuple[DataVerdict, tuple[str, ...]]:
    now = _utc(now_utc, "now_utc")
    generated = _utc(quote.source.generated_at_utc, "generated_at_utc")
    received = _utc(quote.source.received_at_utc, "received_at_utc")
    reasons = []
    if not quote.instrument_id.strip() or not quote.contract_spec_id.strip():
        reasons.append("instrument_or_contract_identity_missing")
    if not quote.source.source_id.strip() or not quote.source.source_version.strip():
        reasons.append("source_identity_or_version_missing")
    if not quote.source.rights_basis.strip():
        reasons.append("data_rights_basis_missing")
    if quote.source.provider_market != quote.market_kind:
        reasons.append("provider_market_mismatch")
    bid, ask = _positive(quote.bid, "bid"), _positive(quote.ask, "ask")
    if ask < bid:
        reasons.append("crossed_quote")
    if generated > received:
        reasons.append("receive_time_precedes_generation")
    if received > now:
        reasons.append("receive_timestamp_in_future")
    age = (now - received).total_seconds()
    if isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int) or max_age_seconds < 0:
        raise MIEDSError("max_age_seconds_must_be_nonnegative_integer")
    generation_age = (now - generated).total_seconds()
    if age > max_age_seconds or generation_age > max_age_seconds:
        reasons.append("quote_stale")
    if quote.quality is not DataVerdict.PASS:
        reasons.append("upstream_quality_not_pass")
    if not quote.complete:
        reasons.append("quote_incomplete")
    return (DataVerdict.PASS, ()) if not reasons else (DataVerdict.REJECT, tuple(sorted(set(reasons))))


def compare_quotes(
    quotes: Iterable[QuoteObservation], *, reference_source_id: str,
    now_utc: str, max_age_seconds: int, max_deviation_bps: float,
) -> QuoteComparison:
    rows = tuple(quotes)
    if len(rows) < 2:
        raise MIEDSError("at_least_two_sources_required")
    if not reference_source_id.strip():
        raise MIEDSError("reference_source_id_required")
    if isinstance(max_deviation_bps, bool) or not isinstance(max_deviation_bps, (int, float)) or not math.isfinite(max_deviation_bps) or max_deviation_bps < 0:
        raise MIEDSError("max_deviation_bps_invalid")
    source_ids = [q.source.source_id for q in rows]
    if any(not isinstance(source_id, str) or not source_id.strip() for source_id in source_ids):
        raise MIEDSError("quote_source_id_required")
    if len(source_ids) != len(set(source_ids)):
        raise MIEDSError("duplicate_quote_source_id")
    first = rows[0]
    identity = (first.instrument_id, first.market_kind, first.contract_spec_id)
    if any((q.instrument_id, q.market_kind, q.contract_spec_id) != identity for q in rows):
        return QuoteComparison(first.instrument_id, False, DataVerdict.REJECT, None, None, None, None,
                               tuple(sorted(q.source.source_id for q in rows)),
                               ("market_or_contract_mismatch_not_comparable",))
    reasons = []
    for q in rows:
        verdict, why = validate_quote(q, now_utc=now_utc, max_age_seconds=max_age_seconds)
        if verdict is not DataVerdict.PASS:
            reasons.extend(f"{q.source.source_id}:{item}" for item in why)
    references = [q for q in rows if q.source.source_id == reference_source_id]
    if len(references) != 1:
        reasons.append("reference_source_missing_or_ambiguous")
        reference = None
    else:
        reference = references[0]
    mids = [(q.bid + q.ask) / 2 for q in rows]
    if reference is None:
        deviation = None
    else:
        ref_mid = (reference.bid + reference.ask) / 2
        deviation = max(abs(mid - ref_mid) / ref_mid * 10000 for mid in mids)
        if deviation > max_deviation_bps:
            reasons.append("cross_source_price_divergence")
    verdict = DataVerdict.PASS if not reasons else DataVerdict.REJECT
    return QuoteComparison(first.instrument_id, True, verdict, reference_source_id if reference else None,
                           (min(q.bid for q in rows), max(q.bid for q in rows)),
                           (min(q.ask for q in rows), max(q.ask for q in rows)),
                           deviation, tuple(sorted(q.source.source_id for q in rows)),
                           tuple(sorted(set(reasons))))


@dataclass(frozen=True)
class TimeframeObservation:
    instrument_id: str
    timeframe: str
    bias: str
    as_of_utc: str
    evidence_id: str
    source_ids: tuple[str, ...]
    candle_final: bool


@dataclass(frozen=True)
class MultiTimeframeAssessment:
    instrument_id: str
    evaluation_time_utc: str
    timeframe_biases: tuple[tuple[str, str], ...]
    aligned_timeframes: tuple[str, ...]
    conflicting_timeframes: tuple[str, ...]
    missing_timeframes: tuple[str, ...]
    status: str


@dataclass(frozen=True)
class PairReturn:
    instrument_id: str
    base_currency: str
    quote_currency: str
    return_fraction: float
    source_ids: tuple[str, ...]
    as_of_utc: str
    data_verdict: DataVerdict


def assess_multi_timeframe(
    observations: Iterable[TimeframeObservation], *, instrument_id: str,
    evaluation_time_utc: str, required_timeframes: Iterable[str] = TIMEFRAMES,
    reference_bias: str | None = None,
) -> MultiTimeframeAssessment:
    """Preserve MTF conflicts; reject future, unfinished or duplicate snapshots."""
    evaluation = _utc(evaluation_time_utc, "evaluation_time_utc")
    rows = tuple(observations)
    raw_required = tuple(required_timeframes)
    if not instrument_id.strip() or not raw_required:
        raise MIEDSError("instrument_and_required_timeframes_required")
    if any(timeframe not in TIMEFRAMES for timeframe in raw_required):
        raise MIEDSError("required_timeframe_not_supported")
    if len(raw_required) != len(set(raw_required)):
        raise MIEDSError("required_timeframes_must_be_unique")
    required = raw_required
    seen = set()
    biases = []
    missing = []
    for row in rows:
        if row.instrument_id != instrument_id:
            raise MIEDSError("multi_timeframe_instrument_mismatch")
        if row.timeframe not in TIMEFRAMES or row.timeframe in seen:
            raise MIEDSError("unsupported_or_duplicate_timeframe")
        seen.add(row.timeframe)
        observed = _utc(row.as_of_utc, "timeframe_as_of_utc")
        if observed > evaluation:
            raise MIEDSError("future_timeframe_observation")
        if not row.candle_final:
            raise MIEDSError("incomplete_timeframe_candle")
        if row.bias not in {"BULLISH", "BEARISH", "NEUTRAL", "UNKNOWN"}:
            raise MIEDSError("invalid_timeframe_bias")
        if not isinstance(row.evidence_id, str) or not row.evidence_id.strip() or not row.source_ids:
            raise MIEDSError("timeframe_evidence_or_source_missing")
        if any(not isinstance(source_id, str) or not source_id.strip() for source_id in row.source_ids):
            raise MIEDSError("timeframe_source_id_invalid")
        if len(row.source_ids) != len(set(row.source_ids)):
            raise MIEDSError("timeframe_source_ids_must_be_unique")
        biases.append((row.timeframe, row.bias))
    for timeframe in required:
        if timeframe not in seen:
            missing.append(timeframe)
    if reference_bias is None:
        by_timeframe = dict(biases)
        reference_bias = next((by_timeframe[tf] for tf in ("MN1", "W1", "D1", "H4")
                               if tf in by_timeframe and by_timeframe[tf] not in {"NEUTRAL", "UNKNOWN"}), None)
    if reference_bias is not None and reference_bias not in {"BULLISH", "BEARISH"}:
        raise MIEDSError("reference_bias_must_be_directional")
    conflicts = tuple(sorted(tf for tf, bias in biases
                             if reference_bias and bias in {"BULLISH", "BEARISH"} and bias != reference_bias))
    aligned = tuple(sorted(tf for tf, bias in biases
                           if reference_bias and bias == reference_bias))
    status = "INSUFFICIENT_DATA" if missing or not biases else ("CONFLICTED" if conflicts else "ALIGNED_OR_NEUTRAL")
    return MultiTimeframeAssessment(instrument_id, evaluation_time_utc,
                                    tuple(sorted(biases)), aligned, conflicts,
                                    tuple(sorted(missing)), status)


def calculate_currency_strength(pairs: Iterable[PairReturn]) -> dict[str, float]:
    """Cross-sectional relative strength from validated, same-horizon pair returns."""
    rows = tuple(pairs)
    if not rows:
        raise MIEDSError("currency_strength_requires_pair_returns")
    valid_rows = tuple(row for row in rows if row.data_verdict is DataVerdict.PASS)
    if not valid_rows:
        raise MIEDSError("no_validated_pair_returns")
    horizon = {_utc(row.as_of_utc, "as_of_utc") for row in valid_rows}
    if len(horizon) != 1:
        raise MIEDSError("validated_currency_returns_must_share_as_of_time")
    contributions: dict[str, list[float]] = {}
    for row in valid_rows:
        if not row.source_ids or any(not isinstance(source_id, str) or not source_id.strip() for source_id in row.source_ids):
            raise MIEDSError("validated_pair_source_ids_required")
        base, quote = row.base_currency, row.quote_currency
        if (not isinstance(base, str) or not isinstance(quote, str)
                or len(base) != 3 or len(quote) != 3
                or not base.isascii() or not quote.isascii()
                or not base.isalpha() or not quote.isalpha()
                or base != base.upper() or quote != quote.upper() or base == quote):
            raise MIEDSError("currency_codes_must_be_distinct_uppercase_iso_style_codes")
        if isinstance(row.return_fraction, bool) or not isinstance(row.return_fraction, (int, float)) or not math.isfinite(row.return_fraction):
            raise MIEDSError("pair_return_must_be_finite_numeric")
        contributions.setdefault(base, []).append(row.return_fraction)
        contributions.setdefault(quote, []).append(-row.return_fraction)
    if not contributions:
        raise MIEDSError("no_validated_pair_returns")
    return {currency: round(sum(values) / len(values), 10)
            for currency, values in sorted(contributions.items())}


def score_opportunity(components: Mapping[str, float | None]) -> OpportunityScore:
    """Fixed transparent weights; any missing component yields no numeric score.

    Weights are a baseline contract only and must be calibrated on frozen,
    point-in-time historical data before production use.
    """
    weights = {
        "regime": 10, "structure": 12, "liquidity": 10, "trigger": 14,
        "mtf": 12, "fundamental": 8, "volume": 6, "statistics": 10,
        "execution": 8, "risk_reward": 10,
    }
    unknown = set(components) - set(weights)
    if unknown:
        raise MIEDSError("unknown_score_components:" + ",".join(sorted(unknown)))
    missing = tuple(sorted(set(weights) - set(components)))
    invalid = []
    total = 0.0
    for name, weight in weights.items():
        value = components.get(name)
        if value is None:
            missing += (name,)
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            invalid.append(name)
        else:
            total += weight * float(value)
    if invalid:
        raise MIEDSError("invalid_score_components:" + ",".join(sorted(invalid)))
    if missing:
        return OpportunityScore(None, "INSUFFICIENT_DATA", tuple(sorted(set(missing))))
    return OpportunityScore(round(total, 2), "UNVALIDATED_BASELINE", ())


def build_entry_map(
    *, side: str, entry_low: float, entry_high: float, ideal_entry: float,
    trigger_price: float, stop_loss: float, take_profits: Iterable[float],
    transaction_cost_price: float, setup_expires_at_utc: str,
) -> EntryMap:
    side = side.upper()
    if side not in {"BUY", "SELL"}:
        raise MIEDSError("side_must_be_buy_or_sell")
    low, high, ideal = (_positive(entry_low, "entry_low"), _positive(entry_high, "entry_high"),
                        _positive(ideal_entry, "ideal_entry"))
    trigger, stop = _positive(trigger_price, "trigger_price"), _positive(stop_loss, "stop_loss")
    cost = transaction_cost_price
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        raise MIEDSError("transaction_cost_price_must_be_nonnegative_finite")
    if low > high or not low <= ideal <= high:
        raise MIEDSError("entry_zone_or_ideal_entry_invalid")
    targets = tuple(_positive(x, "take_profit") for x in take_profits)
    if not targets:
        raise MIEDSError("at_least_one_take_profit_required")
    if side == "BUY":
        if not stop < low or trigger <= 0 or any(b <= a for a, b in zip(targets, targets[1:])) or any(x <= ideal for x in targets):
            raise MIEDSError("buy_levels_not_directionally_consistent")
        risk = ideal - stop + cost
        rewards = tuple(x - ideal - cost for x in targets)
    else:
        if not stop > high or any(b >= a for a, b in zip(targets, targets[1:])) or any(x >= ideal for x in targets):
            raise MIEDSError("sell_levels_not_directionally_consistent")
        risk = stop - ideal + cost
        rewards = tuple(ideal - x - cost for x in targets)
    if risk <= 0 or any(reward <= 0 for reward in rewards):
        raise MIEDSError("cost_adjusted_risk_or_reward_nonpositive")
    expiry = _utc(setup_expires_at_utc, "setup_expires_at_utc").isoformat().replace("+00:00", "Z")
    return EntryMap(side, low, high, ideal, trigger, stop, targets, float(cost),
                    expiry, tuple(round(reward / risk, 4) for reward in rewards))


def scan_opportunities(
    opportunities: Iterable[Opportunity], *, now_utc: str,
    trigger_confirmations: Mapping[str, bool],
    material_conflicts: Iterable[str] = (),
    max_age_seconds: int = 300, evidence_max_age_seconds: int | None = None,
    high_quality_threshold: float = 80.0, developing_threshold: float = 65.0,
    limit: int = 10,
    session_open_by_opportunity: Mapping[str, bool] | None = None,
    source_health_state_by_id: Mapping[str, str] | None = None,
    require_source_health: bool = True,
    defer_account_risk_gate: bool = False,
    surveillance_state_by_opportunity: Mapping[str, str] | None = None,
) -> OpportunityScanReport:
    """Rank evidence-backed candidates without producing execution instructions."""
    now = _utc(now_utc, "now_utc")
    if (isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int)
            or max_age_seconds < 0):
        raise MIEDSError("max_age_seconds_must_be_nonnegative_integer")
    if (evidence_max_age_seconds is not None
            and (isinstance(evidence_max_age_seconds, bool)
                 or not isinstance(evidence_max_age_seconds, int)
                 or evidence_max_age_seconds < 0)):
        raise MIEDSError("evidence_max_age_seconds_must_be_nonnegative_integer")
    for value, name in ((high_quality_threshold, "high_quality_threshold"),
                        (developing_threshold, "developing_threshold")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise MIEDSError(f"{name}_must_be_between_0_and_100")
    if developing_threshold > high_quality_threshold:
        raise MIEDSError("developing_threshold_cannot_exceed_high_quality_threshold")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise MIEDSError("limit_must_be_positive_integer")
    if session_open_by_opportunity is not None:
        if not isinstance(session_open_by_opportunity, Mapping):
            raise MIEDSError("session_status_must_be_mapping")
        for opportunity_id, is_open in session_open_by_opportunity.items():
            if not isinstance(opportunity_id, str) or not opportunity_id.strip():
                raise MIEDSError("session_status_opportunity_id_required")
            if not isinstance(is_open, bool):
                raise MIEDSError("session_status_value_must_be_boolean")
    if not isinstance(require_source_health, bool):
        raise MIEDSError("require_source_health_must_be_boolean")
    if not isinstance(defer_account_risk_gate, bool):
        raise MIEDSError("defer_account_risk_gate_must_be_boolean")
    if surveillance_state_by_opportunity is not None:
        if not isinstance(surveillance_state_by_opportunity, Mapping):
            raise MIEDSError("surveillance_state_must_be_mapping")
        for opportunity_id, state in surveillance_state_by_opportunity.items():
            if not isinstance(opportunity_id, str) or not opportunity_id.strip():
                raise MIEDSError("surveillance_opportunity_id_required")
            if not isinstance(state, str) or not state.strip():
                raise MIEDSError("surveillance_state_must_be_nonempty_string")
    if source_health_state_by_id is not None:
        if not isinstance(source_health_state_by_id, Mapping):
            raise MIEDSError("source_health_state_must_be_mapping")
        for source_id, state in source_health_state_by_id.items():
            if not isinstance(source_id, str) or not source_id.strip():
                raise MIEDSError("source_health_source_id_required")
            if not isinstance(state, str) or not state.strip():
                raise MIEDSError("source_health_state_must_be_nonempty_string")
    conflicts = set(material_conflicts)
    seen = set()
    ranked = []
    waiting = []
    rejected = []
    no_trade = []
    developing = []
    high = []
    for opportunity in opportunities:
        if not isinstance(opportunity, Opportunity):
            raise MIEDSError("scanner_accepts_only_opportunity_records")
        oid = opportunity.opportunity_id
        if not isinstance(oid, str) or not oid.strip() or oid in seen:
            raise MIEDSError("opportunity_ids_must_be_nonempty_and_unique")
        seen.add(oid)
        as_of = _utc(opportunity.as_of_utc, "opportunity_as_of_utc")
        score = opportunity.score.score
        item = None
        evidence_source_ids: set[str] = set()
        evidence_ids_seen: set[str] = set()
        evidence_issue: tuple[str, str] | None = None
        for evidence in opportunity.supporting_evidence + opportunity.contradictory_evidence:
            if not isinstance(evidence, Evidence):
                raise MIEDSError("scanner_requires_typed_evidence")
            if (not isinstance(evidence.evidence_id, str) or not evidence.evidence_id.strip()
                    or not isinstance(evidence.category, str) or not evidence.category.strip()
                    or not isinstance(evidence.statement, str) or not evidence.statement.strip()
                    or not isinstance(evidence.source_ids, tuple) or not evidence.source_ids
                    or not isinstance(evidence.verdict, DataVerdict)):
                raise MIEDSError("scanner_evidence_contract_invalid")
            if evidence.evidence_id in evidence_ids_seen:
                raise MIEDSError("scanner_evidence_ids_must_be_unique")
            evidence_ids_seen.add(evidence.evidence_id)
            observed = _utc(evidence.observed_at_utc, "evidence_observed_at_utc")
            if observed > now:
                evidence_issue = ("REJECTED", "future_evidence_observation")
                break
            if (evidence_max_age_seconds is not None
                    and (now - observed).total_seconds() > evidence_max_age_seconds
                    and evidence in opportunity.supporting_evidence):
                evidence_issue = ("WAIT", "evidence_snapshot_stale")
                break
            for source_id in evidence.source_ids:
                if not isinstance(source_id, str) or not source_id.strip():
                    raise MIEDSError("source_health_evidence_source_id_required")
                evidence_source_ids.add(source_id)
        if evidence_issue is None:
            if any(row.verdict is DataVerdict.REJECT for row in opportunity.supporting_evidence):
                evidence_issue = ("REJECTED", "supporting_evidence_rejected")
            elif any(row.verdict is not DataVerdict.PASS for row in opportunity.supporting_evidence):
                evidence_issue = ("WAIT", "supporting_evidence_not_validated")
        if as_of > now:
            item = OpportunityScanItem(oid, "REJECTED", "future_opportunity_snapshot", score)
            rejected.append(item)
        elif (now - as_of).total_seconds() > max_age_seconds:
            item = OpportunityScanItem(oid, "WAIT", "opportunity_snapshot_stale", score)
            waiting.append(item)
        elif evidence_issue is not None:
            disposition, reason = evidence_issue
            item = OpportunityScanItem(oid, disposition, reason, score)
            (rejected if disposition == "REJECTED" else waiting).append(item)
        elif opportunity.data_verdict is DataVerdict.REJECT:
            item = OpportunityScanItem(oid, "REJECTED", "market_data_rejected", score)
            rejected.append(item)
        elif opportunity.data_verdict is not DataVerdict.PASS or opportunity.entry_map is None:
            item = OpportunityScanItem(oid, "WAIT", "validated_data_or_entry_map_missing", score)
            waiting.append(item)
        elif _utc(opportunity.entry_map.setup_expires_at_utc, "setup_expiry") <= now:
            item = OpportunityScanItem(oid, "NO_TRADE", "setup_expired", score)
            no_trade.append(item)
        elif opportunity.risk_gate in {"BLOCKED", "VETO"} or opportunity.prop_gate == "BLOCKED":
            item = OpportunityScanItem(oid, "REJECTED", "risk_or_prop_veto", score)
            rejected.append(item)
        elif not defer_account_risk_gate and opportunity.prop_gate == "RULE_UNVERIFIED":
            item = OpportunityScanItem(oid, "WAIT", "prop_rules_unverified", score)
            waiting.append(item)
        elif defer_account_risk_gate and (
            opportunity.risk_gate not in {"WAIT", "APPROVED", "APPROVED_WITH_LIMITS"}
            or opportunity.prop_gate not in {"RULE_UNVERIFIED", "APPROVED", "APPROVED_WITH_LIMITS", "NOT_APPLICABLE"}
        ):
            item = OpportunityScanItem(oid, "WAIT", "account_gate_input_status_unknown", score)
            waiting.append(item)
        elif not defer_account_risk_gate and (
            opportunity.risk_gate not in {"APPROVED", "APPROVED_WITH_LIMITS"}
            or opportunity.prop_gate not in {"APPROVED", "APPROVED_WITH_LIMITS", "NOT_APPLICABLE"}
        ):
            item = OpportunityScanItem(oid, "WAIT", "risk_or_prop_review_pending", score)
            waiting.append(item)
        elif require_source_health and source_health_state_by_id is None:
            item = OpportunityScanItem(oid, "WAIT", "source_health_snapshot_missing", score)
            waiting.append(item)
        elif source_health_state_by_id is not None and not evidence_source_ids:
            item = OpportunityScanItem(oid, "WAIT", "source_health_evidence_missing", score)
            waiting.append(item)
        elif source_health_state_by_id is not None and evidence_source_ids.difference(source_health_state_by_id):
            item = OpportunityScanItem(oid, "WAIT", "source_health_status_missing", score)
            waiting.append(item)
        elif source_health_state_by_id is not None and any(
            source_health_state_by_id[source_id] != "RECENT_SUCCESS_REPORTED"
            for source_id in evidence_source_ids
        ):
            item = OpportunityScanItem(oid, "WAIT", "source_health_not_eligible", score)
            waiting.append(item)
        elif surveillance_state_by_opportunity is None or oid not in surveillance_state_by_opportunity:
            item = OpportunityScanItem(oid, "WAIT", "surveillance_status_missing", score)
            waiting.append(item)
        elif surveillance_state_by_opportunity[oid] != "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED":
            item = OpportunityScanItem(oid, "WAIT", f"surveillance_gate:{surveillance_state_by_opportunity[oid]}", score)
            waiting.append(item)
        elif session_open_by_opportunity is not None and oid not in session_open_by_opportunity:
            item = OpportunityScanItem(oid, "WAIT", "session_status_missing", score)
            waiting.append(item)
        elif session_open_by_opportunity is not None and session_open_by_opportunity[oid] is False:
            item = OpportunityScanItem(oid, "WAIT", "outside_configured_trading_session", score)
            waiting.append(item)
        elif oid in conflicts:
            item = OpportunityScanItem(oid, "WAIT", "material_evidence_conflict", score)
            waiting.append(item)
        elif trigger_confirmations.get(oid) is not True:
            item = OpportunityScanItem(oid, "WAIT", "entry_trigger_not_confirmed", score)
            waiting.append(item)
        elif (opportunity.score.status != "UNVALIDATED_BASELINE"
                or score is None or isinstance(score, bool)
                or not isinstance(score, (int, float)) or not math.isfinite(score)
                or not 0 <= score <= 100):
            item = OpportunityScanItem(oid, "WAIT", "opportunity_score_unavailable_or_invalid", score)
            waiting.append(item)
        else:
            item = OpportunityScanItem(oid, "CANDIDATE_FOR_HUMAN_REVIEW", "all_scanner_gates_passed", float(score))
            ranked.append(item)
            if score >= high_quality_threshold:
                high.append(item)
            elif score >= developing_threshold:
                developing.append(item)
    order = lambda row: (-float(row.score if row.score is not None else -1), row.opportunity_id)
    ranked.sort(key=order)
    high.sort(key=order)
    developing.sort(key=order)
    return OpportunityScanReport(tuple(ranked[:limit]), tuple(high), tuple(developing),
                                 tuple(waiting), tuple(rejected), tuple(no_trade))


def transition_setup(
    *, opportunity_id: str, previous: SetupState | None, new: SetupState,
    occurred_at_utc: str, reason: str, evidence_ids: Iterable[str] = (),
) -> LifecycleEvent:
    if not opportunity_id.strip() or not reason.strip():
        raise MIEDSError("opportunity_id_and_transition_reason_required")
    _utc(occurred_at_utc, "occurred_at_utc")
    if new not in _ALLOWED_TRANSITIONS.get(previous, set()):
        raise MIEDSError(f"invalid_lifecycle_transition:{previous}->{new}")
    evidence = tuple(sorted(set(evidence_ids)))
    if new in {SetupState.DATA_VALIDATED, SetupState.ENTRY_CONFIRMED, SetupState.RISK_APPROVED} and not evidence:
        raise MIEDSError("evidence_required_for_validation_or_approval_transition")
    return LifecycleEvent(opportunity_id, previous, new, occurred_at_utc, reason, evidence)


def final_decision(
    *, data_verdict: DataVerdict, score: OpportunityScore,
    trigger_confirmed: bool, risk_gate: str, prop_gate: str,
    material_conflict: bool, setup_expired: bool = False,
) -> FinalDecision:
    if data_verdict is DataVerdict.REJECT:
        return FinalDecision.REJECT
    if (data_verdict is not DataVerdict.PASS
            or score.status != "UNVALIDATED_BASELINE"
            or score.score is None
            or isinstance(score.score, bool)
            or not isinstance(score.score, (int, float))
            or not math.isfinite(score.score)
            or not 0 <= score.score <= 100):
        return FinalDecision.INSUFFICIENT_DATA
    if risk_gate in {"BLOCKED", "VETO"} or prop_gate == "BLOCKED":
        return FinalDecision.REJECT
    if prop_gate == "RULE_UNVERIFIED":
        return FinalDecision.RULE_UNVERIFIED
    if setup_expired:
        return FinalDecision.NO_TRADE
    if material_conflict or not trigger_confirmed or risk_gate not in {"APPROVED", "APPROVED_WITH_LIMITS"} or prop_gate not in {"APPROVED", "NOT_APPLICABLE"}:
        return FinalDecision.WAIT
    # MIEDS never returns BUY/SELL as an execution instruction. The directional
    # side belongs in the Opportunity; the decision remains a review disposition.
    return FinalDecision.WAIT


def persist_lifecycle_event(journal, event: LifecycleEvent, *, actor_ref: str) -> object:
    """Append lifecycle audit to the existing Phase 3 analysis_run event family."""
    payload = {
        "schema_version": "mieds.lifecycle.v1",
        "opportunity_id": event.opportunity_id,
        "previous_state": event.previous_state.value if event.previous_state else None,
        "new_state": event.new_state.value,
        "occurred_at_utc": event.occurred_at_utc,
        "reason": event.reason,
        "evidence_ids": list(event.evidence_ids),
        "execution_allowed": False,
    }
    identity = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return journal.append(
        event_id=f"mieds-{identity[:32]}", event_type="analysis_run",
        subject_id=event.opportunity_id, actor_ref=actor_ref,
        recorded_at_utc=event.occurred_at_utc,
        idempotency_key=f"mieds-lifecycle:{identity}", payload=payload,
    )

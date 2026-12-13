"""The eight consensus voters.

Each voter is a pure function of a MarketView: no clock, no I/O, no state. A
MarketView only holds bars that were closed at the decision time, so a voter
cannot look ahead. Four voters are directional (trend, momentum, market
structure, DXY correlation). Four are context conditions (volatility regime,
session, spread/liquidity, news window) that endorse, abstain or block.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from mgx.consensus import indicators as ind
from mgx.consensus.market import MarketView, TF_SECONDS
from mgx.consensus.model import Stance, Vote, VoterKind, make_vote
from mgx.session_calendar import SessionDefinition

D, C = VoterKind.DIRECTIONAL, VoterKind.CONTEXT


class Voter(Protocol):
    name: str
    kind: VoterKind

    def vote(self, view: MarketView) -> Vote: ...


def _clip(value: float) -> float:
    return max(0.0, min(1.0, value))


def _abstain(name: str, kind: VoterKind, reason: str, detail: str = "") -> Vote:
    return make_vote(name, kind, Stance.ABSTAIN, 0.0, reason, detail)


# --------------------------------------------------------------------------- 1
@dataclass(frozen=True)
class TrendParams:
    timeframes: tuple[str, ...] = ("M15", "H1", "H4")
    fast: int = 20
    slow: int = 50
    atr_period: int = 14
    min_timeframes: int = 2
    min_aligned: int = 2


class MultiTimeframeTrendVoter:
    name = "trend_mtf"
    kind = D

    def __init__(self, params: TrendParams = TrendParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p = self.params
        states: list[tuple[str, str, float]] = []
        for tf in p.timeframes:
            bars = view.bars.get(tf)
            if bars is None:
                continue
            fast = ind.ema_last(bars.closes, p.fast)
            slow = ind.ema_last(bars.closes, p.slow)
            tr = ind.atr(bars.highs, bars.lows, bars.closes, p.atr_period)
            if fast is None or slow is None or tr is None or tr <= 0:
                continue
            close = bars.closes[-1]
            if fast > slow and close > slow:
                state = "UP"
            elif fast < slow and close < slow:
                state = "DOWN"
            else:
                state = "FLAT"
            states.append((tf, state, min(1.0, abs(fast - slow) / tr)))
        detail = ",".join(tf + ":" + s for tf, s, _ in states)
        if len(states) < p.min_timeframes:
            return _abstain(self.name, D, "INSUFFICIENT_HISTORY", detail)
        up = [x for x in states if x[1] == "UP"]
        down = [x for x in states if x[1] == "DOWN"]
        for aligned, stance in ((up, Stance.LONG), (down, Stance.SHORT)):
            if len(aligned) >= p.min_aligned and not (down if stance is Stance.LONG else up):
                strength = sum(x[2] for x in aligned) / len(aligned)
                conf = 0.7 * len(aligned) / len(states) + 0.3 * strength
                return make_vote(self.name, D, stance, _clip(conf),
                                 "TREND_ALIGNED_UP" if stance is Stance.LONG else "TREND_ALIGNED_DOWN",
                                 detail)
        return _abstain(self.name, D, "TREND_MIXED", detail)


# --------------------------------------------------------------------------- 2
@dataclass(frozen=True)
class MomentumParams:
    rsi_period: int = 14
    roc_period: int = 10
    atr_period: int = 14
    long_band: tuple[float, float] = (55.0, 75.0)
    short_band: tuple[float, float] = (25.0, 45.0)
    min_roc_atr: float = 0.3


class MomentumVoter:
    name = "momentum"
    kind = D

    def __init__(self, params: MomentumParams = MomentumParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, b = self.params, view.execution_bars
        rsi = ind.rsi(b.closes, p.rsi_period)
        tr = ind.atr(b.highs, b.lows, b.closes, p.atr_period)
        if rsi is None or tr is None or tr <= 0 or len(b) <= p.roc_period:
            return _abstain(self.name, D, "INSUFFICIENT_HISTORY")
        roc = (b.closes[-1] - b.closes[-1 - p.roc_period]) / tr
        detail = "rsi=%.1f roc_atr=%.2f" % (rsi, roc)
        if rsi > p.long_band[1]:
            return _abstain(self.name, D, "MOMENTUM_EXHAUSTED_UP", detail)
        if rsi < p.short_band[0]:
            return _abstain(self.name, D, "MOMENTUM_EXHAUSTED_DOWN", detail)
        conf = _clip(0.5 * abs(rsi - 50.0) / 25.0 + 0.5 * min(1.0, abs(roc) / 1.5))
        if p.long_band[0] <= rsi <= p.long_band[1] and roc >= p.min_roc_atr:
            return make_vote(self.name, D, Stance.LONG, conf, "MOMENTUM_UP", detail)
        if p.short_band[0] <= rsi <= p.short_band[1] and roc <= -p.min_roc_atr:
            return make_vote(self.name, D, Stance.SHORT, conf, "MOMENTUM_DOWN", detail)
        return _abstain(self.name, D, "MOMENTUM_NEUTRAL", detail)


# --------------------------------------------------------------------------- 3
@dataclass(frozen=True)
class StructureParams:
    k: int = 2
    lookback: int = 120


class MarketStructureVoter:
    """Swing highs/lows, higher-high/higher-low structure and break of structure."""
    name = "market_structure"
    kind = D

    def __init__(self, params: StructureParams = StructureParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, b = self.params, view.execution_bars
        highs, lows = ind.swings(b.highs, b.lows, p.k, p.lookback)
        if len(highs) < 2 or len(lows) < 2:
            return _abstain(self.name, D, "INSUFFICIENT_SWINGS")
        close = b.closes[-1]
        higher_high, higher_low = highs[-1][1] > highs[-2][1], lows[-1][1] > lows[-2][1]
        lower_high, lower_low = highs[-1][1] < highs[-2][1], lows[-1][1] < lows[-2][1]
        struct_up, struct_down = higher_high and higher_low, lower_high and lower_low
        bos_up, bos_down = close > highs[-1][1], close < lows[-1][1]
        detail = "swing_high=%.2f swing_low=%.2f close=%.2f" % (highs[-1][1], lows[-1][1], close)
        if bos_up and not struct_down:
            return make_vote(self.name, D, Stance.LONG, 0.85 if struct_up else 0.65,
                             "BOS_UP", detail)
        if bos_down and not struct_up:
            return make_vote(self.name, D, Stance.SHORT, 0.85 if struct_down else 0.65,
                             "BOS_DOWN", detail)
        if struct_up and not bos_down:
            return make_vote(self.name, D, Stance.LONG, 0.55, "STRUCTURE_HH_HL", detail)
        if struct_down and not bos_up:
            return make_vote(self.name, D, Stance.SHORT, 0.55, "STRUCTURE_LH_LL", detail)
        return _abstain(self.name, D, "STRUCTURE_UNCLEAR", detail)


# --------------------------------------------------------------------------- 4
@dataclass(frozen=True)
class DxyParams:
    timeframe: str = "H1"
    fast: int = 10
    slow: int = 30
    corr_window: int = 48
    min_overlap: int = 40
    max_corr: float = -0.3
    max_age_bars: int = 2


class DxyCorrelationVoter:
    """Optional. Votes against the dollar trend only while gold really trades inversely to it."""
    name = "dxy_correlation"
    kind = D

    def __init__(self, params: DxyParams = DxyParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, dxy = self.params, view.dxy
        gold = view.bars.get(p.timeframe)
        if dxy is None or gold is None or len(dxy) == 0:
            return _abstain(self.name, D, "DXY_NO_DATA")
        if dxy.timeframe != p.timeframe:
            return _abstain(self.name, D, "DXY_TIMEFRAME_MISMATCH")
        last = dxy.last_close_time
        if last is None or view.decision_time_utc - last > timedelta(
                seconds=TF_SECONDS[p.timeframe] * p.max_age_bars):
            return _abstain(self.name, D, "DXY_STALE")
        gold_close = dict(zip(gold.opens, gold.closes))
        dxy_close = dict(zip(dxy.opens, dxy.closes))
        common = sorted(set(gold_close) & set(dxy_close))[-(p.corr_window + 1):]
        if len(common) < p.min_overlap + 1:
            return _abstain(self.name, D, "DXY_INSUFFICIENT_OVERLAP")
        gold_ret = [gold_close[b] / gold_close[a] - 1.0 for a, b in zip(common, common[1:])]
        dxy_ret = [dxy_close[b] / dxy_close[a] - 1.0 for a, b in zip(common, common[1:])]
        corr = ind.pearson(gold_ret, dxy_ret)
        if corr is None:
            return _abstain(self.name, D, "DXY_CORR_UNDEFINED")
        detail = "corr=%.2f" % corr
        if corr > p.max_corr:
            return _abstain(self.name, D, "DXY_CORR_WEAK", detail)
        fast, slow = ind.ema_last(dxy.closes, p.fast), ind.ema_last(dxy.closes, p.slow)
        if fast is None or slow is None:
            return _abstain(self.name, D, "DXY_INSUFFICIENT_HISTORY", detail)
        close = dxy.closes[-1]
        conf = _clip(abs(corr))
        if fast > slow and close > slow:
            return make_vote(self.name, D, Stance.SHORT, conf, "DXY_UP_GOLD_HEADWIND", detail)
        if fast < slow and close < slow:
            return make_vote(self.name, D, Stance.LONG, conf, "DXY_DOWN_GOLD_TAILWIND", detail)
        return _abstain(self.name, D, "DXY_FLAT", detail)


# --------------------------------------------------------------------------- 5
@dataclass(frozen=True)
class VolatilityParams:
    atr_period: int = 14
    baseline_lookback: int = 96
    low_ratio: float = 0.7
    high_ratio: float = 1.8
    shock_ratio: float = 2.5


class VolatilityRegimeVoter:
    name = "volatility_regime"
    kind = C

    def __init__(self, params: VolatilityParams = VolatilityParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, b = self.params, view.execution_bars
        pair = ind.atr_baseline(b.highs, b.lows, b.closes, p.atr_period, p.baseline_lookback)
        if pair is None or pair[1] <= 0:
            return _abstain(self.name, C, "INSUFFICIENT_HISTORY")
        ratio = pair[0] / pair[1]
        detail = "atr_ratio=%.2f" % ratio
        if ratio >= p.shock_ratio:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "VOL_SHOCK", detail)
        if ratio > p.high_ratio:
            return _abstain(self.name, C, "VOL_ELEVATED", detail)
        if ratio < p.low_ratio:
            return _abstain(self.name, C, "VOL_COMPRESSED", detail)
        half = max(p.high_ratio - 1.0, 1.0 - p.low_ratio)
        return make_vote(self.name, C, Stance.ENDORSE, _clip(1.0 - abs(ratio - 1.0) / half),
                         "VOL_NORMAL", detail)


# --------------------------------------------------------------------------- 6
_SESSIONS = (
    SessionDefinition("london", "Europe/London", (0, 1, 2, 3, 4), "08:00", "16:30", "consensus.v1"),
    SessionDefinition("new_york", "America/New_York", (0, 1, 2, 3, 4), "08:00", "17:00", "consensus.v1"),
)
_NY = ZoneInfo("America/New_York")


class SessionVoter:
    """Trade only in the London/New York hours; block the weekend gap and daily rollover."""
    name = "session"
    kind = C

    def vote(self, view: MarketView) -> Vote:
        ny = view.decision_time_utc.astimezone(_NY)
        minutes = ny.hour * 60 + ny.minute
        weekday = ny.weekday()
        if weekday == 5 or (weekday == 6 and minutes < 18 * 60) or (weekday == 4 and minutes >= 16 * 60 + 30):
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SESSION_WEEKEND")
        if 16 * 60 + 45 <= minutes < 18 * 60 + 15:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SESSION_ROLLOVER")
        open_ids = [s.session_id for s in _SESSIONS if s.is_open(view.decision_time_utc)]
        if len(open_ids) == 2:
            return make_vote(self.name, C, Stance.ENDORSE, 1.0, "SESSION_OVERLAP")
        if open_ids:
            return make_vote(self.name, C, Stance.ENDORSE, 0.7, "SESSION_" + open_ids[0].upper())
        return _abstain(self.name, C, "SESSION_OFF_HOURS")


# --------------------------------------------------------------------------- 7
@dataclass(frozen=True)
class SpreadParams:
    atr_period: int = 14
    max_points: float = 60.0
    max_atr_fraction: float = 0.10
    max_median_multiple: float = 2.5
    min_history: int = 10


class SpreadLiquidityVoter:
    """Missing or invalid spread data blocks: no spread, no trade."""
    name = "spread_liquidity"
    kind = C

    def __init__(self, params: SpreadParams = SpreadParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, s, b = self.params, view.spread, view.execution_bars
        if s is None:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_UNKNOWN")
        values = (s.current_points, s.point_size) + tuple(s.recent_points)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or v != v
               or v in (float("inf"), float("-inf")) for v in values) \
                or s.current_points <= 0 or s.point_size <= 0:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_INVALID")
        tr = ind.atr(b.highs, b.lows, b.closes, p.atr_period)
        if tr is None or tr <= 0:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_NO_ATR_REFERENCE")
        atr_fraction = s.current_points * s.point_size / tr
        detail = "points=%.1f atr_fraction=%.3f" % (s.current_points, atr_fraction)
        if s.current_points > p.max_points:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_WIDE", detail)
        if atr_fraction > p.max_atr_fraction:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_VS_ATR", detail)
        ratios = [s.current_points / p.max_points, atr_fraction / p.max_atr_fraction]
        if len(s.recent_points) >= p.min_history:
            ordered = sorted(s.recent_points)
            med = ordered[len(ordered) // 2] if len(ordered) % 2 else \
                (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2.0
            if med > 0 and s.current_points > p.max_median_multiple * med:
                return make_vote(self.name, C, Stance.BLOCK, 1.0, "SPREAD_SPIKE", detail)
        return make_vote(self.name, C, Stance.ENDORSE, _clip(1.0 - max(ratios)),
                         "SPREAD_OK", detail)


# --------------------------------------------------------------------------- 8
@dataclass(frozen=True)
class NewsParams:
    currencies: tuple[str, ...] = ("USD",)
    high_before_minutes: int = 60
    high_after_minutes: int = 30
    medium_window_minutes: int = 15
    max_calendar_age_hours: int = 72


class NewsWindowVoter:
    """Input-driven economic calendar window. No calendar means no trade."""
    name = "news_window"
    kind = C

    def __init__(self, params: NewsParams = NewsParams()) -> None:
        self.params = params

    def vote(self, view: MarketView) -> Vote:
        p, news, now = self.params, view.news, view.decision_time_utc
        if news is None:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "NEWS_DATA_MISSING")
        if news.as_of_utc > now:
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "NEWS_AS_OF_IN_FUTURE")
        if now - news.as_of_utc > timedelta(hours=p.max_calendar_age_hours):
            return make_vote(self.name, C, Stance.BLOCK, 1.0, "NEWS_CALENDAR_STALE")
        medium_hit = None
        for event in sorted(news.events, key=lambda e: (e.release_at_utc, e.event_id)):
            if event.currency.upper() not in p.currencies:
                continue
            impact = event.impact.upper()
            if impact == "LOW":
                continue
            if impact == "MEDIUM":
                window = timedelta(minutes=p.medium_window_minutes)
                if event.release_at_utc - window <= now <= event.release_at_utc + window:
                    medium_hit = medium_hit or event.event_id
                continue
            before = timedelta(minutes=p.high_before_minutes)
            after = timedelta(minutes=p.high_after_minutes)
            if event.release_at_utc - before <= now <= event.release_at_utc + after:
                return make_vote(self.name, C, Stance.BLOCK, 1.0, "NEWS_HIGH_IMPACT_WINDOW",
                                 "event=" + event.event_id[:60])
        if medium_hit is not None:
            return _abstain(self.name, C, "NEWS_MEDIUM_IMPACT_WINDOW", "event=" + medium_hit[:60])
        return make_vote(self.name, C, Stance.ENDORSE, 0.8, "NEWS_CLEAR")


def default_voters() -> tuple[Voter, ...]:
    """The fixed eight-voter panel, in audit order."""
    return (MultiTimeframeTrendVoter(), MomentumVoter(), MarketStructureVoter(),
            DxyCorrelationVoter(), VolatilityRegimeVoter(), SessionVoter(),
            SpreadLiquidityVoter(), NewsWindowVoter())

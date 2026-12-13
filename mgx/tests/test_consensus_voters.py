from datetime import datetime, timedelta, timezone
import unittest

from mgx.consensus.market import (
    ClosedBars, MarketView, NewsEvent, NewsInput, SpreadSample, closed_only,
)
from mgx.consensus.model import Stance, VoterKind
from mgx.consensus.synthetic import build_view, inverse_series, resample, staircase
from mgx.consensus.voters import (
    DxyCorrelationVoter, MarketStructureVoter, MomentumVoter, MultiTimeframeTrendVoter,
    NewsWindowVoter, SessionVoter, SpreadLiquidityVoter, VolatilityRegimeVoter, default_voters,
)
from mgx.market_structure import Candle

UTC = timezone.utc
DECISION = datetime(2026, 3, 10, 14, 0, tzinfo=UTC)          # Tuesday, London/New York overlap
UP = [3.0, 3.0, 2.4, 2.4, -2.1, -2.1, -1.8, 2.7, 3.0, 2.4, -2.1, -1.8]
DOWN = [-v for v in UP]
FLAT = [1.0, -1.0, 1.0, -1.0]


def view(pattern, decision=DECISION, count=4400, **kwargs):
    start = decision - timedelta(minutes=15 * count)
    net = sum(pattern) * count / len(pattern)
    return build_view(staircase(count, start, pattern, start_price=max(2000.0, 1000.0 - net)),
                      decision, **kwargs)


def ok_spread():
    return SpreadSample(25.0, 0.01, tuple([22.0] * 12))


def clear_news(decision=DECISION, events=()):
    return NewsInput(decision - timedelta(hours=2), tuple(events))


def event(minutes_from_decision, impact="HIGH", currency="USD"):
    return NewsEvent("E1", DECISION + timedelta(minutes=minutes_from_decision), impact, currency)


class DirectionalVoterTests(unittest.TestCase):
    def test_trend_long_short_and_mixed(self):
        voter = MultiTimeframeTrendVoter()
        self.assertEqual(voter.vote(view(UP)).stance, Stance.LONG)
        self.assertEqual(voter.vote(view(DOWN)).stance, Stance.SHORT)
        mixed = voter.vote(view(FLAT))
        self.assertEqual((mixed.stance, mixed.reason), (Stance.ABSTAIN, "TREND_MIXED"))

    def test_trend_abstains_without_history(self):
        vote = MultiTimeframeTrendVoter().vote(view(UP, count=80))
        self.assertEqual((vote.stance, vote.reason), (Stance.ABSTAIN, "INSUFFICIENT_HISTORY"))

    def test_momentum_directions(self):
        voter = MomentumVoter()
        self.assertEqual(voter.vote(view(UP)).reason, "MOMENTUM_UP")
        self.assertEqual(voter.vote(view(DOWN)).reason, "MOMENTUM_DOWN")
        self.assertEqual(voter.vote(view(FLAT)).reason, "MOMENTUM_NEUTRAL")

    def test_momentum_refuses_exhausted_moves(self):
        up = MomentumVoter().vote(view([3.0]))
        down = MomentumVoter().vote(view([-3.0]))
        self.assertEqual(up.reason, "MOMENTUM_EXHAUSTED_UP")
        self.assertEqual(down.reason, "MOMENTUM_EXHAUSTED_DOWN")
        self.assertEqual((up.stance, down.stance), (Stance.ABSTAIN, Stance.ABSTAIN))

    def test_structure_votes_follow_swings(self):
        voter = MarketStructureVoter()
        long_vote, short_vote = voter.vote(view(UP)), voter.vote(view(DOWN))
        self.assertEqual((long_vote.stance, short_vote.stance), (Stance.LONG, Stance.SHORT))
        self.assertIn(long_vote.reason, ("BOS_UP", "STRUCTURE_HH_HL"))
        self.assertIn(short_vote.reason, ("BOS_DOWN", "STRUCTURE_LH_LL"))

    def test_structure_needs_swings(self):
        vote = MarketStructureVoter().vote(view([3.0]))
        self.assertEqual(vote.reason, "INSUFFICIENT_SWINGS")

    def test_dxy_abstains_without_data(self):
        vote = DxyCorrelationVoter().vote(view(UP))
        self.assertEqual((vote.stance, vote.reason), (Stance.ABSTAIN, "DXY_NO_DATA"))

    def test_dxy_votes_against_dollar_trend(self):
        start = DECISION - timedelta(minutes=15 * 4400)
        gold = staircase(4400, start, UP)
        h1 = resample(gold, "M15", "H1")
        falling = DxyCorrelationVoter().vote(build_view(gold, DECISION, dxy_h1=inverse_series(h1, scale=0.003)))
        self.assertEqual((falling.stance, falling.reason), (Stance.LONG, "DXY_DOWN_GOLD_TAILWIND"))
        gold_down = staircase(4400, start, DOWN, start_price=8000.0)
        h1d = resample(gold_down, "M15", "H1")
        rising = DxyCorrelationVoter().vote(build_view(gold_down, DECISION, dxy_h1=inverse_series(h1d, scale=0.003, reference=8000.0)))
        self.assertEqual((rising.stance, rising.reason), (Stance.SHORT, "DXY_UP_GOLD_HEADWIND"))

    def test_dxy_abstains_when_correlation_is_not_inverse(self):
        start = DECISION - timedelta(minutes=15 * 4400)
        gold = staircase(4400, start, UP)
        same_way = [Candle(c.timestamp_utc, c.open / 20, c.high / 20, c.low / 20, c.close / 20, 0.0)
                    for c in resample(gold, "M15", "H1")]
        vote = DxyCorrelationVoter().vote(build_view(gold, DECISION, dxy_h1=same_way))
        self.assertEqual(vote.reason, "DXY_CORR_WEAK")

    def test_dxy_stale_series_is_ignored(self):
        start = DECISION - timedelta(minutes=15 * 4400)
        gold = staircase(4400, start, UP)
        old = inverse_series(resample(gold, "M15", "H1"), scale=0.003)[:-6]
        vote = DxyCorrelationVoter().vote(build_view(gold, DECISION, dxy_h1=old))
        self.assertEqual(vote.reason, "DXY_STALE")


def candles_with_tail(calm_count, tail_pattern, tail_wick):
    start = DECISION - timedelta(minutes=15 * (calm_count + len(tail_pattern)))
    rows = staircase(calm_count, start, FLAT, wicks=(0.3,))
    price = rows[-1].close
    for i, change in enumerate(tail_pattern):
        close = price + change
        stamp = (start + timedelta(minutes=15 * (calm_count + i))).isoformat().replace("+00:00", "Z")
        rows.append(Candle(stamp, price, max(price, close) + tail_wick, min(price, close) - tail_wick,
                           close, 1.0))
        price = close
    return rows


class ContextVoterTests(unittest.TestCase):
    def vol(self, rows):
        bars = ClosedBars.build("M15", rows, DECISION)
        return VolatilityRegimeVoter().vote(MarketView("XAUUSD", DECISION, {"M15": bars}))

    def test_volatility_regimes(self):
        self.assertEqual(self.vol(candles_with_tail(300, [1.0, -1.0] * 7, 0.3)).reason, "VOL_NORMAL")
        shock = self.vol(candles_with_tail(300, [6.0, -6.0] * 7, 3.0))
        self.assertEqual((shock.stance, shock.reason), (Stance.BLOCK, "VOL_SHOCK"))
        elevated = self.vol(candles_with_tail(300, [1.0, -1.0] * 7, 1.2))
        self.assertEqual((elevated.stance, elevated.reason), (Stance.ABSTAIN, "VOL_ELEVATED"))
        calm = self.vol(candles_with_tail(300, [0.2, -0.2] * 7, 0.05))
        self.assertEqual((calm.stance, calm.reason), (Stance.ABSTAIN, "VOL_COMPRESSED"))

    def test_volatility_needs_history(self):
        self.assertEqual(self.vol(candles_with_tail(40, [1.0, -1.0] * 7, 0.3)).reason, "INSUFFICIENT_HISTORY")

    def session(self, when):
        return SessionVoter().vote(view(UP, decision=when, count=400))

    def test_session_overlap_and_single_session(self):
        self.assertEqual(self.session(DECISION).reason, "SESSION_OVERLAP")
        london = self.session(datetime(2026, 1, 13, 8, 30, tzinfo=UTC))
        self.assertEqual((london.stance, london.reason), (Stance.ENDORSE, "SESSION_LONDON"))
        new_york = self.session(datetime(2026, 1, 13, 17, 0, tzinfo=UTC))
        self.assertEqual(new_york.reason, "SESSION_NEW_YORK")

    def test_session_off_hours_abstains(self):
        vote = self.session(datetime(2026, 3, 10, 3, 0, tzinfo=UTC))
        self.assertEqual((vote.stance, vote.reason), (Stance.ABSTAIN, "SESSION_OFF_HOURS"))

    def test_session_blocks_rollover_and_weekend(self):
        rollover = self.session(datetime(2026, 3, 10, 21, 30, tzinfo=UTC))
        self.assertEqual((rollover.stance, rollover.reason), (Stance.BLOCK, "SESSION_ROLLOVER"))
        for when in (datetime(2026, 3, 13, 21, 0, tzinfo=UTC),     # Friday after the New York cut-off
                     datetime(2026, 3, 14, 12, 0, tzinfo=UTC),     # Saturday
                     datetime(2026, 3, 15, 12, 0, tzinfo=UTC)):    # Sunday before the reopen
            vote = self.session(when)
            self.assertEqual((vote.stance, vote.reason), (Stance.BLOCK, "SESSION_WEEKEND"), when)

    def spread(self, sample):
        return SpreadLiquidityVoter().vote(view(UP, spread=sample))

    def test_spread_ok_and_failures(self):
        self.assertEqual(self.spread(ok_spread()).reason, "SPREAD_OK")
        for sample, reason in ((None, "SPREAD_UNKNOWN"),
                               (SpreadSample(float("nan"), 0.01), "SPREAD_INVALID"),
                               (SpreadSample(0.0, 0.01), "SPREAD_INVALID"),
                               (SpreadSample(80.0, 0.01), "SPREAD_WIDE"),
                               (SpreadSample(50.0, 0.02), "SPREAD_VS_ATR"),
                               (SpreadSample(30.0, 0.01, tuple([10.0] * 12)), "SPREAD_SPIKE")):
            vote = self.spread(sample)
            self.assertEqual((vote.stance, vote.reason), (Stance.BLOCK, reason))

    def news(self, news):
        return NewsWindowVoter().vote(view(UP, news=news))

    def test_news_clear(self):
        vote = self.news(clear_news(events=[event(300)]))
        self.assertEqual((vote.stance, vote.reason), (Stance.ENDORSE, "NEWS_CLEAR"))

    def test_news_high_impact_window_blocks_before_and_after(self):
        for minutes in (60, 30, 0, -30):
            vote = self.news(clear_news(events=[event(minutes)]))
            self.assertEqual((vote.stance, vote.reason), (Stance.BLOCK, "NEWS_HIGH_IMPACT_WINDOW"), minutes)
        for minutes in (61, -31):
            self.assertEqual(self.news(clear_news(events=[event(minutes)])).reason, "NEWS_CLEAR", minutes)

    def test_news_medium_abstains_and_other_currency_ignored(self):
        medium = self.news(clear_news(events=[event(5, "MEDIUM")]))
        self.assertEqual((medium.stance, medium.reason), (Stance.ABSTAIN, "NEWS_MEDIUM_IMPACT_WINDOW"))
        self.assertEqual(self.news(clear_news(events=[event(5, "HIGH", "EUR")])).reason, "NEWS_CLEAR")
        self.assertEqual(self.news(clear_news(events=[event(5, "LOW")])).reason, "NEWS_CLEAR")

    def test_news_missing_stale_or_future_calendar_blocks(self):
        self.assertEqual(self.news(None).reason, "NEWS_DATA_MISSING")
        stale = NewsInput(DECISION - timedelta(hours=100), ())
        self.assertEqual(self.news(stale).reason, "NEWS_CALENDAR_STALE")
        future = NewsInput(DECISION + timedelta(minutes=1), ())
        self.assertEqual(self.news(future).reason, "NEWS_AS_OF_IN_FUTURE")


class PanelTests(unittest.TestCase):
    def test_default_panel_is_eight_voters_in_fixed_order(self):
        voters = default_voters()
        self.assertEqual([v.name for v in voters], [
            "trend_mtf", "momentum", "market_structure", "dxy_correlation",
            "volatility_regime", "session", "spread_liquidity", "news_window"])
        self.assertEqual([v.kind for v in voters[:4]], [VoterKind.DIRECTIONAL] * 4)
        self.assertEqual([v.kind for v in voters[4:]], [VoterKind.CONTEXT] * 4)

    def test_every_vote_has_reason_code_and_valid_stance(self):
        market = view(UP, spread=ok_spread(), news=clear_news())
        for voter in default_voters():
            vote = voter.vote(market)
            self.assertEqual((vote.voter, vote.kind), (voter.name, voter.kind))
            self.assertRegex(vote.reason, r"^[A-Z][A-Z0-9_]+$")

    def test_voters_are_pure(self):
        market = view(UP, spread=ok_spread(), news=clear_news())
        for voter in default_voters():
            self.assertEqual(voter.vote(market), voter.vote(market))


if __name__ == "__main__":
    unittest.main()

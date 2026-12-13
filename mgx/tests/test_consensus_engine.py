from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import unittest

from mgx.consensus import (
    ConsensusConfig, ConsensusEngine, FinalAction, LookAheadError, MarketView, ReferenceRiskGate,
    RiskGateInputs, RiskGateVerdict, Side, Stance, Vote, VoterKind,
)
from mgx.consensus.audit import audit_rows, write_jsonl
from mgx.consensus.execution import ExecutionParams, XAUUSD_REFERENCE_SPEC, plan_execution
from mgx.consensus.grid import (
    GridPoint, PARAMETER_GRID, build_engine, grid_points, grid_sha256, trials_tested,
)
from mgx.consensus.market import ClosedBars, NewsInput, SpreadSample, closed_only
from mgx.consensus.synthetic import build_view, inverse_series, resample, staircase
from mgx.consensus.voters import default_voters

UTC = timezone.utc
DECISION = datetime(2026, 3, 10, 14, 0, tzinfo=UTC)
UP = [3.0, 3.0, 2.4, 2.4, -2.1, -2.1, -1.8, 2.7, 3.0, 2.4, -2.1, -1.8]
SPEC = XAUUSD_REFERENCE_SPEC


class StubVoter:
    def __init__(self, name, kind, stance, confidence=0.8, fail=False):
        self.name, self.kind, self.stance, self.confidence, self.fail = name, kind, stance, confidence, fail

    def vote(self, view):
        if self.fail:
            raise RuntimeError("boom")
        return Vote(self.name, self.kind, self.stance, 0.0 if self.stance is Stance.ABSTAIN else self.confidence,
                    "STUB_" + self.stance.value)


NAMES = ("trend_mtf", "momentum", "market_structure", "dxy_correlation")
CTX = ("volatility_regime", "session", "spread_liquidity", "news_window")


def stub_panel(directional=Stance.LONG, context=Stance.ENDORSE, overrides=None):
    panel = [StubVoter(n, VoterKind.DIRECTIONAL, directional) for n in NAMES]
    panel += [StubVoter(n, VoterKind.CONTEXT, context) for n in CTX]
    for index, voter in (overrides or {}).items():
        panel[index] = voter
    return panel


def real_view(decision=DECISION, count=4400, pattern=UP, with_dxy=True, **kwargs):
    start = decision - timedelta(minutes=15 * count)
    gold = staircase(count, start, pattern)
    dxy = inverse_series(resample(gold, "M15", "H1"), scale=0.003) if with_dxy else None
    options = dict(dxy_h1=dxy, spread=SpreadSample(25.0, 0.01, tuple([22.0] * 12)),
                   news=NewsInput(decision - timedelta(hours=2), ()))
    options.update(kwargs)
    return gold, build_view(gold, decision, **options)


class CountingGate(ReferenceRiskGate):
    calls = 0

    def evaluate(self, request):
        type(self).calls += 1
        return super().evaluate(request)


class ConsensusPlusGateTests(unittest.TestCase):
    def setUp(self):
        self.gold, self.view = real_view()

    def engine(self, gate=None, voters=None, **kwargs):
        return ConsensusEngine(gate or ReferenceRiskGate(), voters or stub_panel(), **kwargs)

    def test_real_panel_reaches_eight_of_eight_on_clean_uptrend(self):
        decision = ConsensusEngine(ReferenceRiskGate(), default_voters()).decide(self.view, SPEC, 10000.0)
        self.assertTrue(decision.consensus.passed, decision.consensus.reason)
        self.assertEqual((decision.consensus.agree, decision.consensus.side), (8, Side.LONG))
        self.assertEqual(decision.action, FinalAction.SHADOW_WOULD_ENTER)

    def test_shipped_locks_are_reported_and_execution_is_never_allowed(self):
        decision = self.engine().decide(self.view, SPEC, 10000.0)
        self.assertEqual(decision.action, FinalAction.SHADOW_WOULD_ENTER)
        self.assertEqual(decision.gate.lock_reasons,
                         ("EXECUTION_BUILD_LOCKED", "START_DISABLED", "NEW_ENTRIES_DISABLED"))
        self.assertFalse(decision.execution_allowed)
        self.assertTrue(decision.shadow_only)
        self.assertFalse(decision.gate.execution_permitted)

    def test_execution_allowed_stays_false_even_with_every_lock_open(self):
        gate = ReferenceRiskGate(RiskGateInputs(execution_build_enabled=True, start_enabled=True,
                                                allow_new_entries=True))
        decision = self.engine(gate).decide(self.view, SPEC, 10000.0)
        self.assertEqual(decision.gate.lock_reasons, ())
        self.assertTrue(decision.gate.execution_permitted)
        self.assertFalse(decision.execution_allowed)
        with self.assertRaises(Exception):
            decision.execution_allowed = True

    def test_risk_gate_veto_overrides_eight_of_eight_consensus(self):
        vetoes = {
            "PAUSED": RiskGateInputs(paused=True),
            "STATE_UNHEALTHY": RiskGateInputs(state_healthy=False),
            "DEVICE_ID_MISMATCH": RiskGateInputs(device_id_mismatch=True),
            "PROFILE_BLOCKED": RiskGateInputs(account_profile="PROP_FUNDED"),
            "SGB_AUTOMATED_ENTRIES_NOT_PERMITTED": RiskGateInputs(sgb_account_size=10000),
            "DAILY_LOSS_LIMIT_REACHED": RiskGateInputs(daily_loss_used_pct=1.0),
            "TOTAL_DRAWDOWN_LIMIT_REACHED": RiskGateInputs(total_drawdown_pct=5.0),
            "MAX_POSITIONS_REACHED": RiskGateInputs(open_positions=3),
            "RISK_STATE_INVALID": RiskGateInputs(open_risk_pct=float("nan")),
        }
        for reason, inputs in vetoes.items():
            decision = self.engine(ReferenceRiskGate(inputs)).decide(self.view, SPEC, 10000.0)
            self.assertEqual(decision.consensus.agree, 8, reason)
            self.assertTrue(decision.consensus.passed, reason)
            self.assertEqual(decision.action, FinalAction.RISK_VETO, reason)
            self.assertEqual(decision.reason, reason)
            self.assertIsNone(decision.plan, reason)
            self.assertEqual(decision.effective_risk_pct, 0.0, reason)

    def test_gate_cannot_raise_risk_it_can_only_cap_it(self):
        class Greedy:
            def evaluate(self, request):
                return RiskGateVerdict((), (), 9.0)

        decision = self.engine(Greedy()).decide(self.view, SPEC, 10000.0)
        self.assertEqual(decision.effective_risk_pct, ExecutionParams().risk_pct)
        self.assertLessEqual(decision.plan.risk_pct, ExecutionParams().risk_pct)
        tight = ReferenceRiskGate(RiskGateInputs(daily_loss_used_pct=0.9))
        capped = self.engine(tight).decide(self.view, SPEC, 10000.0)
        self.assertAlmostEqual(capped.effective_risk_pct, 0.1, places=6)
        self.assertLessEqual(capped.plan.risk_pct, 0.1 + 1e-9)

    def test_broken_gate_fails_closed(self):
        class Exploding:
            def evaluate(self, request):
                raise RuntimeError("down")

        class WrongType:
            def evaluate(self, request):
                return True

        class NotANumber:
            def evaluate(self, request):
                return RiskGateVerdict((), (), float("nan"))

        for gate in (Exploding(), WrongType(), NotANumber()):
            decision = self.engine(gate).decide(self.view, SPEC, 10000.0)
            self.assertEqual((decision.action, decision.reason), (FinalAction.RISK_VETO, "RISK_GATE_ERROR"))
            self.assertIsNone(decision.plan)

    def test_zero_cap_is_a_veto(self):
        class Zero:
            def evaluate(self, request):
                return RiskGateVerdict((), (), 0.0)

        decision = self.engine(Zero()).decide(self.view, SPEC, 10000.0)
        self.assertEqual((decision.action, decision.reason), (FinalAction.RISK_VETO, "RISK_CAP_ZERO"))

    def test_gate_is_not_consulted_when_consensus_fails(self):
        CountingGate.calls = 0
        panel = stub_panel(overrides={3: StubVoter("dxy_correlation", VoterKind.DIRECTIONAL, Stance.SHORT)})
        decision = self.engine(CountingGate(), panel).decide(self.view, SPEC, 10000.0)
        self.assertEqual((decision.action, decision.reason), (FinalAction.NO_TRADE, "OPPOSITE_VETO"))
        self.assertEqual(CountingGate.calls, 0)
        self.assertIsNone(decision.gate)

    def test_crashing_voters_fail_closed(self):
        directional_crash = stub_panel(overrides={0: StubVoter(NAMES[0], VoterKind.DIRECTIONAL, Stance.LONG, fail=True)})
        d1 = self.engine(voters=directional_crash).decide(self.view, SPEC, 10000.0)
        crashed = [v for v in d1.consensus.votes if v.reason == "VOTER_ERROR"]
        self.assertEqual([(v.voter, v.stance) for v in crashed], [(NAMES[0], Stance.ABSTAIN)])
        context_crash = stub_panel(overrides={7: StubVoter(CTX[3], VoterKind.CONTEXT, Stance.ENDORSE, fail=True)})
        d2 = self.engine(voters=context_crash).decide(self.view, SPEC, 10000.0)
        self.assertEqual((d2.action, d2.reason), (FinalAction.NO_TRADE, "BLOCKED_BY_CONTEXT"))

    def test_stale_data_is_no_trade(self):
        later = DECISION + timedelta(minutes=45)
        stale = MarketView("XAUUSD", later, {tf: ClosedBars.build(tf, b.candles, later)
                                           for tf, b in self.view.bars.items()},
                           self.view.spread, self.view.news, None)
        decision = self.engine().decide(stale, SPEC, 10000.0)
        self.assertEqual((decision.action, decision.reason), (FinalAction.NO_TRADE, "DATA_STALE"))

    def test_engine_rejects_unreachable_quorum(self):
        with self.assertRaises(Exception):
            ConsensusEngine(ReferenceRiskGate(), stub_panel(), ConsensusConfig(min_agree=9, min_participation=9))


class DeterminismAndLookAheadTests(unittest.TestCase):
    def test_same_inputs_give_identical_decisions_and_audit(self):
        gold, view_a = real_view()
        _, view_b = real_view()
        engine = ConsensusEngine(ReferenceRiskGate(), default_voters())
        first, second = engine.decide(view_a, SPEC, 10000.0), engine.decide(view_b, SPEC, 10000.0)
        self.assertEqual(first, second)
        self.assertEqual(first.decision_id, second.decision_id)
        self.assertEqual(json.dumps(audit_rows(first), sort_keys=True), json.dumps(audit_rows(second), sort_keys=True))

    def test_decision_id_changes_when_a_closed_bar_changes(self):
        gold, base = real_view()
        altered = list(gold)
        last = altered[-1]
        altered[-1] = replace(last, close=last.close + 0.5, high=last.high + 0.5)
        view2 = build_view(altered, DECISION, spread=base.spread, news=base.news)
        engine = ConsensusEngine(ReferenceRiskGate(), default_voters())
        self.assertNotEqual(engine.decide(base, SPEC, 10000.0).decision_id,
                            engine.decide(view2, SPEC, 10000.0).decision_id)

    def test_unclosed_bar_is_rejected(self):
        gold, _ = real_view()
        with self.assertRaises(LookAheadError):
            ClosedBars.build("M15", gold, DECISION - timedelta(minutes=15))
        with self.assertRaises(LookAheadError):
            ClosedBars.build("M15", gold[-3:], DECISION - timedelta(minutes=1))

    def test_view_rejects_bars_built_for_another_decision_time(self):
        gold, view = real_view()
        other = ClosedBars.build("M15", closed_only(gold, "M15", DECISION - timedelta(hours=1)),
                                 DECISION - timedelta(hours=1))
        with self.assertRaises(LookAheadError):
            MarketView("XAUUSD", DECISION, {"M15": other})

    def test_votes_ignore_everything_after_the_decision_time(self):
        start = DECISION - timedelta(minutes=15 * 4400)
        full = staircase(4400 + 400, start, UP)                  # 400 bars exist after the decision
        truncated = staircase(4400, start, UP)
        poisoned = list(full[:4400]) + [replace(c, open=1.0, high=9999.0, low=0.5, close=5000.0)
                                        for c in full[4400:]]
        kwargs = dict(spread=SpreadSample(25.0, 0.01), news=NewsInput(DECISION - timedelta(hours=2), ()))
        views = [build_view(rows, DECISION, **kwargs) for rows in (full, truncated, poisoned)]
        reference = [v.vote(views[1]) for v in default_voters()]
        for other in (views[0], views[2]):
            self.assertEqual([v.vote(other) for v in default_voters()], reference)
        self.assertEqual(views[0].execution_bars.closes, views[2].execution_bars.closes)

    def test_closed_only_excludes_the_forming_bar(self):
        gold, _ = real_view()
        mid_bar = DECISION + timedelta(minutes=7)
        kept = closed_only(gold + staircase(1, DECISION, UP), "M15", mid_bar)
        self.assertEqual(kept[-1].timestamp_utc, gold[-1].timestamp_utc)


class ExecutionPlanTests(unittest.TestCase):
    def setUp(self):
        _, self.view = real_view()
        self.atr = 3.5285714285714027

    def test_long_plan_is_sized_from_risk_percent_and_rounded_down(self):
        params = ExecutionParams()
        plan, reason = plan_execution(Side.LONG, self.view, SPEC, 10000.0, params, 0.25)
        self.assertEqual(reason, "PLAN_OK")
        distance = params.sl_atr_mult * self.atr
        self.assertAlmostEqual(plan.stop_distance, distance, places=1)
        self.assertLessEqual(plan.risk_cash, 25.0)
        self.assertGreater(plan.risk_cash, 25.0 - 0.01 * distance * 100.0 - 0.01)
        self.assertAlmostEqual(plan.lots / 0.01, round(plan.lots / 0.01), places=6)
        entry = self.view.execution_bars.closes[-1] + 25 * 0.01
        self.assertAlmostEqual(plan.entry_price, entry, places=2)
        self.assertAlmostEqual(entry - plan.exit.stop_loss, distance, places=1)
        self.assertAlmostEqual(plan.exit.take_profit - entry, 2.0 * distance, places=1)
        self.assertLess(plan.exit.breakeven_trigger_price, plan.exit.trail_start_price)
        self.assertLess(plan.exit.trail_start_price, plan.exit.take_profit)
        self.assertTrue(plan.shadow_only)

    def test_short_plan_mirrors_long(self):
        plan, _ = plan_execution(Side.SHORT, self.view, SPEC, 10000.0, ExecutionParams(), 0.25)
        self.assertGreater(plan.exit.stop_loss, plan.entry_price)
        self.assertLess(plan.exit.take_profit, plan.entry_price)

    def test_never_rounds_up_to_the_minimum_lot(self):
        plan, reason = plan_execution(Side.LONG, self.view, SPEC, 100.0, ExecutionParams(), 0.25)
        self.assertIsNone(plan)
        self.assertEqual(reason, "PLAN_LOT_BELOW_MIN")

    def test_invalid_inputs_produce_no_plan(self):
        for equity, risk, reason in ((0.0, 0.25, "PLAN_EQUITY_INVALID"), (float("nan"), 0.25, "PLAN_EQUITY_INVALID"),
                                     (10000.0, 0.0, "PLAN_RISK_ZERO")):
            plan, got = plan_execution(Side.LONG, self.view, SPEC, equity, ExecutionParams(), risk)
            self.assertEqual((plan, got), (None, reason))
        wide = replace(SPEC, stops_level_points=10000.0)
        self.assertEqual(plan_execution(Side.LONG, self.view, wide, 10000.0, ExecutionParams(), 0.25)[1],
                         "PLAN_STOP_INSIDE_STOPS_LEVEL")

    def test_lot_cap_at_broker_maximum(self):
        spec = replace(SPEC, volume_max=0.02)
        plan, _ = plan_execution(Side.LONG, self.view, spec, 10000.0, ExecutionParams(), 0.25)
        self.assertEqual(plan.lots, 0.02)

    def test_exit_ladder_must_be_ordered(self):
        with self.assertRaises(Exception):
            ExecutionParams(breakeven_at_r=2.0, trail_start_r=1.5).validate()


class AuditTests(unittest.TestCase):
    def test_every_vote_and_stage_is_audited_with_reason_codes(self):
        _, view = real_view()
        decision = ConsensusEngine(ReferenceRiskGate(), default_voters()).decide(view, SPEC, 10000.0)
        rows = audit_rows(decision)
        events = [r["event"] for r in rows]
        self.assertEqual(events.count("CONSENSUS_VOTE"), 8)
        self.assertEqual(events[-4:], ["CONSENSUS_RESULT", "RISK_GATE_VERDICT", "EXECUTION_PLAN", "CONSENSUS_DECISION"])
        vote_rows = [r for r in rows if r["event"] == "CONSENSUS_VOTE"]
        self.assertEqual([r["voter"] for r in vote_rows], [v.name for v in default_voters()])
        for row in vote_rows:
            self.assertTrue(row["reason_code"])
            self.assertIn(row["stance"], {"LONG", "SHORT", "ABSTAIN", "ENDORSE", "BLOCK"})
        for row in rows:
            self.assertEqual(row["decision_id"], decision.decision_id)
            self.assertIs(row["execution_allowed"], False)
            self.assertIs(row["shadow_only"], True)
        gate_row = next(r for r in rows if r["event"] == "RISK_GATE_VERDICT")
        self.assertIn("EXECUTION_BUILD_LOCKED", gate_row["detail"])

    def test_vetoed_and_no_trade_decisions_are_audited(self):
        _, view = real_view()
        vetoed = ConsensusEngine(ReferenceRiskGate(RiskGateInputs(paused=True)), default_voters()).decide(view, SPEC, 10000.0)
        rows = audit_rows(vetoed)
        self.assertEqual(next(r for r in rows if r["event"] == "RISK_GATE_VERDICT")["reason_code"], "PAUSED")
        self.assertEqual(rows[-1]["stance"], "RISK_VETO")
        self.assertNotIn("EXECUTION_PLAN", [r["event"] for r in rows])
        no_trade = ConsensusEngine(ReferenceRiskGate(), default_voters()).decide(
            real_view(spread=None)[1], SPEC, 10000.0)
        self.assertEqual(no_trade.reason, "BLOCKED_BY_CONTEXT")
        reasons = {r["voter"]: r["reason_code"] for r in audit_rows(no_trade) if r["event"] == "CONSENSUS_VOTE"}
        self.assertEqual(reasons["spread_liquidity"], "SPREAD_UNKNOWN")

    def test_jsonl_roundtrip(self):
        _, view = real_view()
        rows = audit_rows(ConsensusEngine(ReferenceRiskGate(), default_voters()).decide(view, SPEC, 10000.0))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.jsonl"
            self.assertEqual(write_jsonl(rows, path), len(rows))
            self.assertEqual([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()], rows)


class GridAndBoundaryTests(unittest.TestCase):
    def test_grid_is_frozen_and_counted(self):
        self.assertEqual(trials_tested(), 12)
        self.assertEqual(len(grid_points()), len(set(grid_points())))
        self.assertEqual(PARAMETER_GRID["min_agree"], (5, 6, 7))
        self.assertEqual(grid_sha256(), "f2cac6a30521e2b35632841975e703cc1f36ec37e60e77dcc22f5bd99b4db39c")

    def test_engines_are_built_only_from_grid_points(self):
        for point in grid_points():
            engine = build_engine(point, ReferenceRiskGate())
            self.assertEqual(engine.config.min_agree, point.min_agree)
            self.assertEqual(engine.execution.sl_atr_mult, point.sl_atr_mult)
        with self.assertRaises(ValueError):
            build_engine(GridPoint(4, 20, 50, 1.5), ReferenceRiskGate())

    def test_package_has_no_network_broker_or_process_access(self):
        forbidden = ("import socket", "import urllib", "import requests", "import http", "import subprocess",
                     "import ssl", "MetaTrader5", "import os", "datetime.now", "time.time", "utcnow")
        for path in sorted(Path(__file__).resolve().parents[1].joinpath("consensus").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, text, path.name + ": " + token)

    def test_default_gate_inputs_match_the_shipped_ea_locks(self):
        ea = Path(__file__).resolve().parents[2].joinpath("mt5", "Experts", "MGX_Risk_Manager.mq5")
        source = ea.read_text(encoding="utf-8", errors="replace")
        self.assertIn("#define MGX_EXECUTION_BUILD_ENABLED false", source)
        self.assertIn("input bool               InpStartEnabled=false;", source)
        self.assertIn("input bool               InpAllowNewEntries=false;", source)
        defaults = RiskGateInputs()
        self.assertEqual((defaults.execution_build_enabled, defaults.start_enabled, defaults.allow_new_entries),
                         (False, False, False))

    def test_package_constants_declare_shadow_only(self):
        import mgx.consensus as consensus
        self.assertTrue(consensus.SHADOW_ONLY)
        self.assertFalse(consensus.EXECUTION_ALLOWED)


if __name__ == "__main__":
    unittest.main()

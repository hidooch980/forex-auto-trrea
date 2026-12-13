from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from mgx.ea_command_contract import (
    COLUMN_ORDER, CommandContractError, EaLocalState, ExitProposal,
    build_command, command_checksum, decode_exit_proposal, ea_veto_check,
    exit_proposal_check, exit_proposal_from_smart_exit, load_schema,
    read_command_csv, validate_command, write_command_csv,
)
from mgx.market_regime import RegimeGateDecision
from mgx.smart_exit.src.smart_tpsl import manage_open_trade

NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
ALLOW = RegimeGateDecision("ALLOW", 1.0, "TRENDING_UP", "TREND", ())
REDUCE = RegimeGateDecision("REDUCE", 0.5, "HIGH_VOLATILITY", "HIGH_VOLATILITY", ("regime_high_volatility",))
BLOCK = RegimeGateDecision("BLOCK", 0.0, "RANGE", "RANGE", ("economic_event_gate_missing",))


def command(**changes):
    values = dict(seq=7, profile_id="DEMO", symbol="EURUSD", side="BUY",
                  base_risk_percent=0.4, regime_gate=ALLOW, now_utc=NOW,
                  nonce="0123456789ABCDEF0123456789ABCDEF")
    values.update(changes)
    return build_command(**values)


def state(**changes):
    values = dict(symbol="EURUSD", profile_id="DEMO", profile_allows_validation=True,
                  state_healthy=True, daily_lock=False, equity_drawdown_lock=False,
                  spread_allowed=True, free_margin_allowed=True,
                  aggregate_open_risk_allowed=True, own_positions=0,
                  max_positions_per_symbol=1, account_positions=0,
                  max_total_positions=3, allow_long=True, allow_short=True,
                  local_risk_cap_percent=0.5, last_seq=0)
    values.update(changes)
    return EaLocalState(**values)


class CommandContractTests(unittest.TestCase):
    def test_schema_columns_match_python_contract_and_are_non_executing(self):
        schema = load_schema()
        self.assertEqual(tuple(schema["x-mgx-column-order"]), COLUMN_ORDER)
        self.assertEqual(schema["required"], list(COLUMN_ORDER))
        self.assertIs(schema["x-mgx-execution-enabled"], False)
        self.assertEqual(schema["properties"]["trade_signal"]["const"], "NO_TRADE")
        self.assertEqual(schema["properties"]["execution_allowed"]["const"], "false")
        for field in ("contract_version", "seq", "nonce", "expires_at_utc", "profile_id", "symbol",
                      "side", "proposed_risk_percent", "regime_verdict", "exit_proposal", "sha256"):
            self.assertIn(field, schema["required"])

    def test_built_record_is_checksummed_no_trade_and_scaled_by_regime(self):
        record = command(regime_gate=REDUCE)
        self.assertEqual(record["trade_signal"], "NO_TRADE")
        self.assertEqual(record["execution_allowed"], "false")
        self.assertEqual(record["proposed_risk_percent"], "0.2")
        self.assertEqual(record["regime_verdict"], "REDUCE")
        self.assertEqual(record["expires_at_utc"], "2026-12-13T12:02:00Z")
        self.assertEqual(record["sha256"], command_checksum([record[c] for c in COLUMN_ORDER[:-1]]))
        self.assertRegex(record["sha256"], r"^[0-9A-F]{64}$")

    def test_block_verdict_forces_zero_risk(self):
        record = command(regime_gate=BLOCK)
        self.assertEqual(record["proposed_risk_percent"], "0")
        forged = dict(record, proposed_risk_percent="0.4")
        forged["sha256"] = command_checksum([forged[c] for c in COLUMN_ORDER[:-1]])
        with self.assertRaisesRegex(CommandContractError, "block_verdict_requires_zero_risk"):
            validate_command(forged)

    def test_tampering_expiry_and_authority_claims_fail_closed(self):
        record = command()
        with self.assertRaisesRegex(CommandContractError, "sha256_mismatch"):
            validate_command(dict(record, side="SELL"))
        with self.assertRaisesRegex(CommandContractError, "command_expired"):
            validate_command(record, now_utc=NOW + timedelta(seconds=121))
        for field, value in (("trade_signal", "BUY"), ("execution_allowed", "true"),
                             ("contract_version", "2.0"), ("profile_id", "LIVE")):
            with self.subTest(field=field):
                with self.assertRaises(CommandContractError):
                    validate_command(dict(record, **{field: value}))
        with self.assertRaises(CommandContractError):
            command(regime_gate=RegimeGateDecision("ALLOW", 1.0, "RANGE", "RANGE", (), execution_allowed=True))

    def test_csv_round_trip_is_header_plus_one_ascii_record(self):
        record = command(exit_proposal=ExitProposal(42, 1.1, 0.5, ("break_even", "partial_close_1r")))
        with tempfile.TemporaryDirectory() as folder:
            path = write_command_csv(Path(folder) / "MGX_EA_Command_63012026_EURUSD.csv", record)
            lines = path.read_text(encoding="ascii").splitlines()
            self.assertEqual(lines[0].split(","), list(COLUMN_ORDER))
            self.assertEqual(len(lines), 2)
            self.assertEqual(read_command_csv(path, now_utc=NOW), record)
            path.write_text(lines[0] + "\n" + lines[1] + ",extra\n", encoding="ascii")
            with self.assertRaises(CommandContractError):
                read_command_csv(path)

    def test_smart_exit_management_becomes_contract_exit_proposal(self):
        management = manage_open_trade("BUY", 1.1000, 1.1030, 0.0010, 1.0985,
                                       {"initial_risk": 0.0015})
        proposal = exit_proposal_from_smart_exit(management, position_ticket=99)
        self.assertIsNotNone(proposal)
        self.assertIn("break_even", proposal.reasons)
        self.assertIn("atr_trailing", proposal.reasons)
        self.assertIn("partial_close_1r", proposal.reasons)
        self.assertEqual(decode_exit_proposal(proposal.encode()), proposal)
        record = command(exit_proposal=proposal)
        self.assertTrue(record["exit_proposal"].startswith("ticket=99;new_sl="))
        idle = manage_open_trade("BUY", 1.1000, 1.1001, 0.0010, 1.0985, {"initial_risk": 0.0015})
        self.assertIsNone(exit_proposal_from_smart_exit(idle, position_ticket=99))


class EaVetoMirrorTests(unittest.TestCase):
    def test_clean_demo_proposal_would_be_accepted_but_never_executes(self):
        verdict, reasons = ea_veto_check(command(), state(), now_utc=NOW)
        self.assertEqual((verdict, reasons), ("WOULD_ACCEPT", ()))

    def test_every_local_veto_blocks(self):
        cases = {
            "state_unhealthy": dict(state_healthy=False),
            "daily_lock": dict(daily_lock=True),
            "equity_drawdown_lock": dict(equity_drawdown_lock=True),
            "spread": dict(spread_allowed=False),
            "free_margin": dict(free_margin_allowed=False),
            "aggregate_open_risk": dict(aggregate_open_risk_allowed=False),
            "max_positions_per_symbol": dict(own_positions=1),
            "max_total_positions": dict(account_positions=3),
            "profile_blocked": dict(profile_allows_validation=False),
            "proposed_risk_above_local_cap": dict(local_risk_cap_percent=0.1),
            "seq_replay_or_stale": dict(last_seq=7),
            "symbol_mismatch": dict(symbol="GBPUSD"),
            "side_disabled": dict(allow_long=False),
        }
        for reason, change in cases.items():
            with self.subTest(reason=reason):
                verdict, reasons = ea_veto_check(command(), state(**change), now_utc=NOW)
                self.assertEqual(verdict, "WOULD_VETO")
                self.assertIn(reason, reasons)

    def test_non_demo_profiles_block_even_when_selected_consistently(self):
        for profile in ("PERSONAL_REAL", "PROP_CHALLENGE", "PROP_FUNDED"):
            with self.subTest(profile=profile):
                verdict, reasons = ea_veto_check(command(profile_id=profile),
                                                 state(profile_id=profile), now_utc=NOW)
                self.assertEqual(verdict, "WOULD_VETO")
                self.assertIn("profile_blocked", reasons)

    def test_regime_block_expiry_and_tamper_veto(self):
        self.assertIn("regime_block", ea_veto_check(command(regime_gate=BLOCK), state(), now_utc=NOW)[1])
        self.assertIn("command_expired", ea_veto_check(command(), state(), now_utc=NOW + timedelta(hours=1))[1])
        self.assertEqual(ea_veto_check(dict(command(), side="SELL"), state(), now_utc=NOW),
                         ("WOULD_VETO", ("contract_invalid",)))


class ExitProposalCheckTests(unittest.TestCase):
    def check(self, **changes):
        values = dict(is_buy=True, current_sl=1.0980, proposed_sl=1.1000, bid=1.1030, ask=1.1031,
                      point=0.00001, stops_level_points=10, freeze_level_points=5,
                      position_volume=0.10, close_fraction=0.5, volume_step=0.01,
                      volume_min=0.01, initial_risk_baseline=0.0015)
        values.update(changes)
        return exit_proposal_check(**values)

    def test_valid_tighten_and_partial_close_is_accepted(self):
        self.assertEqual(self.check(), ("WOULD_ACCEPT", ()))
        self.assertEqual(self.check(is_buy=False, current_sl=1.1080, proposed_sl=1.1050), ("WOULD_ACCEPT", ()))

    def test_loosening_wrong_side_stops_and_freeze_levels_are_vetoed(self):
        self.assertIn("sl_not_tighter", self.check(proposed_sl=1.0970)[1])
        self.assertIn("sl_wrong_side", self.check(proposed_sl=1.1035)[1])
        self.assertIn("stops_level", self.check(proposed_sl=1.10295)[1])
        self.assertIn("freeze_level", self.check(current_sl=1.10298, proposed_sl=1.10299, stops_level_points=0)[1])

    def test_volume_step_rules_for_partial_close(self):
        self.assertIn("partial_volume_below_min", self.check(position_volume=0.01, proposed_sl=0)[1])
        self.assertIn("remaining_volume_below_min",
                      self.check(position_volume=0.03, close_fraction=0.7, volume_min=0.02, proposed_sl=0)[1])
        self.assertIn("close_fraction_invalid", self.check(close_fraction=1.0)[1])

    def test_missing_risk_baseline_fails_closed(self):
        for baseline in (-1.0, 0.0):
            with self.subTest(baseline=baseline):
                verdict, reasons = self.check(initial_risk_baseline=baseline)
                self.assertEqual(verdict, "WOULD_VETO")
                self.assertIn("risk_baseline_missing", reasons)
        self.assertEqual(self.check(bid=float("nan")), ("WOULD_VETO", ("invalid_input",)))


if __name__ == "__main__":
    unittest.main()

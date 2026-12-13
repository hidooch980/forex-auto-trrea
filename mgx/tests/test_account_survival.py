import tempfile
import unittest
from pathlib import Path

from mgx.phase3_runtime import Phase3Journal

from mgx.account_survival import (
    AccountLimitPolicy, AccountProfile, AccountRegistry, AccountSnapshot,
    AccountType, AccountProfileId, AccountPhase, AccountTradeMode,
    DrawdownMode, LimitKind, MeasurementBasis, PermissionStatus,
    PositionRisk, PositionSizeRequest, PropRuleSet, TerminalAccountEvidence,
    TradePermissionGateway,
    TradeProposal, aggregate_multi_account_risk, assess_payout_eligibility,
    calculate_position_size, emergency_protection_state, evaluate_account,
    assess_account_profile, persist_account_twin,
)


def profile(*, account_type=AccountType.PROP, ruleset_id="rules-v1", firm="Example Prop"):
    return AccountProfile("acct-1", account_type, firm, "USD", "Europe/Berlin",
        "00:00", 10000, 100, 50, ruleset_id)


def rules(*, mode=DrawdownMode.STATIC, daily_kind=LimitKind.AMOUNT,
          daily_value=500, max_kind=LimitKind.AMOUNT, max_value=1000,
          daily_basis=MeasurementBasis.EQUITY, max_basis=MeasurementBasis.EQUITY):
    return PropRuleSet("rules-v1", "Example Prop", "2026.1",
        "https://official.example/rules", "2026-12-01T00:00:00Z",
        "2026-12-01T00:00:00Z", "Europe/Berlin", "00:00",
        daily_kind, daily_value, daily_basis, max_kind, max_value,
        max_basis, mode, verified_by="human-review-record-1",
        payout_minimum_days=5, payout_minimum_profit=300,
        payout_consistency_pct=40, payout_wait_days=14)


def snapshot(**overrides):
    values = dict(account_id="acct-1", as_of_utc="2026-12-04T10:00:00Z",
        balance=10000, equity=9700, daily_reference_balance=10000,
        daily_reference_equity=10000, daily_reference_at_utc="2026-12-04T00:00:00Z",
        high_watermark_balance=10500, high_watermark_equity=10500,
        used_margin=1000, floating_pnl=-300, open_stop_risk=100,
        consecutive_losses=2, trading_days=6, last_payout_at_utc=None,
        best_day_profit=100, total_profit=500, connection_healthy=True)
    values.update(overrides)
    return AccountSnapshot(**values)


class AccountRegistryTests(unittest.TestCase):
    def test_account_and_rule_ids_are_immutable(self):
        registry = AccountRegistry()
        registry.register_account(profile())
        registry.register_ruleset(rules())
        with self.assertRaisesRegex(ValueError, "account_id_already_registered"):
            registry.register_account(profile())
        with self.assertRaisesRegex(ValueError, "ruleset_id_is_immutable"):
            registry.register_ruleset(rules())

    def test_profile_requires_timezone_and_base_currency(self):
        with self.assertRaisesRegex(ValueError, "timezone_name_unknown"):
            profile().__class__("a", AccountType.REAL, "Broker", "USD",
                "Not/AZone", "00:00", 1000, 100, 50).validate()



class FourAccountProfileTests(unittest.TestCase):
    def make_profile(self, profile_id, account_type, phase, trade_mode):
        return AccountProfile(
            "acct-1", account_type, "Example Firm", "USD", "Europe/Berlin",
            "00:00", 10000, 100, 50, "profile-rules-v1",
            profile_id=profile_id, phase=phase, expected_trade_mode=trade_mode,
        )

    def test_demo_without_terminal_evidence_is_not_execution_authorized(self):
        item = self.make_profile(
            AccountProfileId.DEMO, AccountType.DEMO, AccountPhase.NONE,
            AccountTradeMode.DEMO,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
        )
        self.assertEqual(result.status, PermissionStatus.INSUFFICIENT_DATA)
        self.assertEqual(result.reason, "demo_terminal_evidence_missing")
        self.assertFalse(result.validation_eligible)
        self.assertFalse(result.execution_allowed)

    def test_demo_with_terminal_evidence_is_validation_only(self):
        item = self.make_profile(
            AccountProfileId.DEMO, AccountType.DEMO, AccountPhase.NONE,
            AccountTradeMode.DEMO,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
            terminal_evidence=TerminalAccountEvidence(
                "acct-1", AccountTradeMode.DEMO, "terminal-instance:test",
                "evidence:test-terminal-account", "2026-12-09T12:00:00Z",
                "test-reviewer",
            ),
        )
        self.assertEqual(result.status, PermissionStatus.VALIDATION_ONLY)
        self.assertTrue(result.validation_eligible)
        self.assertFalse(result.execution_allowed)

    def test_demo_account_survival_guard_never_approves_execution(self):
        item = self.make_profile(
            AccountProfileId.DEMO, AccountType.DEMO, AccountPhase.NONE,
            AccountTradeMode.DEMO,
        )
        twin, guard = evaluate_account(item, snapshot(), rules=None)
        self.assertEqual(twin.rule_compliance_status, "BLOCKED")
        self.assertIn("demo_profile_is_validation_only", guard.blockers[0])

    def test_demo_terminal_evidence_for_other_account_or_mode_is_rejected(self):
        item = self.make_profile(
            AccountProfileId.DEMO, AccountType.DEMO, AccountPhase.NONE,
            AccountTradeMode.DEMO,
        )
        evidence = TerminalAccountEvidence(
            "different-account", AccountTradeMode.REAL, "terminal-instance:test",
            "evidence:test-terminal-account", "2026-12-09T12:00:00Z",
            "test-reviewer",
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
            terminal_evidence=evidence,
        )
        self.assertEqual(result.status, PermissionStatus.INSUFFICIENT_DATA)
        self.assertEqual(
            result.reason, "demo_terminal_evidence_identity_or_mode_mismatch",
        )
        self.assertFalse(result.execution_allowed)

    def test_prop_challenge_without_phase_specific_rules_is_unverified(self):
        item = self.make_profile(
            AccountProfileId.PROP_CHALLENGE, AccountType.PROP,
            AccountPhase.CHALLENGE, AccountTradeMode.DEMO,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
        )
        self.assertEqual(result.status, PermissionStatus.RULE_UNVERIFIED)
        self.assertFalse(result.execution_allowed)

    def test_verified_challenge_rules_still_do_not_unlock_non_demo_profile(self):
        from dataclasses import replace
        item = self.make_profile(
            AccountProfileId.PROP_CHALLENGE, AccountType.PROP,
            AccountPhase.CHALLENGE, AccountTradeMode.DEMO,
        )
        verified_challenge_rules = replace(
            rules(), ruleset_id="profile-rules-v1", firm="Example Firm",
            phase=AccountPhase.CHALLENGE,
        )
        waiting = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
            rules=verified_challenge_rules,
        )
        self.assertEqual(waiting.status, PermissionStatus.BLOCKED)
        self.assertEqual(waiting.reason, "demo_gates_not_passed")
        owner_approved_but_still_out_of_scope = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
            rules=verified_challenge_rules, demo_gates_passed=True,
            owner_approved=True,
        )
        self.assertEqual(
            owner_approved_but_still_out_of_scope.status, PermissionStatus.BLOCKED,
        )
        self.assertFalse(owner_approved_but_still_out_of_scope.execution_allowed)

    def test_prop_funded_does_not_reuse_challenge_rules(self):
        from dataclasses import replace
        item = self.make_profile(
            AccountProfileId.PROP_FUNDED, AccountType.PROP,
            AccountPhase.FUNDED, AccountTradeMode.REAL,
        )
        challenge_rules = replace(rules(), phase=AccountPhase.CHALLENGE)
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.REAL,
            rules=challenge_rules,
        )
        self.assertEqual(result.status, PermissionStatus.RULE_UNVERIFIED)
        self.assertEqual(result.reason, "prop_ruleset_identity_or_phase_mismatch")
        self.assertFalse(result.execution_allowed)

    def test_prop_funded_without_its_own_rules_is_blocked_unverified(self):
        item = self.make_profile(
            AccountProfileId.PROP_FUNDED, AccountType.PROP,
            AccountPhase.FUNDED, AccountTradeMode.DEMO,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
        )
        self.assertEqual(result.status, PermissionStatus.RULE_UNVERIFIED)
        self.assertFalse(result.execution_allowed)

    def test_personal_real_without_owner_policy_is_blocked(self):
        item = self.make_profile(
            AccountProfileId.PERSONAL_REAL, AccountType.REAL,
            AccountPhase.NONE, AccountTradeMode.REAL,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.REAL,
        )
        self.assertEqual(result.status, PermissionStatus.BLOCKED)
        self.assertEqual(result.reason, "owner_account_limit_policy_missing")
        self.assertFalse(result.execution_allowed)

    def test_observed_trade_mode_mismatch_blocks_profile(self):
        item = self.make_profile(
            AccountProfileId.PERSONAL_REAL, AccountType.REAL,
            AccountPhase.NONE, AccountTradeMode.REAL,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.DEMO,
        )
        self.assertEqual(result.status, PermissionStatus.BLOCKED)
        self.assertEqual(result.reason, "observed_account_trade_mode_mismatch")
        self.assertFalse(result.execution_allowed)

    def test_unknown_observed_trade_mode_blocks_profile(self):
        item = self.make_profile(
            AccountProfileId.DEMO, AccountType.DEMO, AccountPhase.NONE,
            AccountTradeMode.DEMO,
        )
        result = assess_account_profile(
            item, observed_trade_mode=AccountTradeMode.UNKNOWN,
        )
        self.assertEqual(result.status, PermissionStatus.BLOCKED)
        self.assertFalse(result.execution_allowed)

    def test_every_new_profile_is_blocked_by_permission_gateway(self):
        base_snapshot = snapshot()
        proposal = TradeProposal(
            "profile-order", "acct-1", "EURUSD", "BUY", 0.1, 0.01,
            10000, 5, 1000, "USD_RISK", True, True,
        )
        profiles = (
            self.make_profile(AccountProfileId.DEMO, AccountType.DEMO,
                AccountPhase.NONE, AccountTradeMode.DEMO),
            self.make_profile(AccountProfileId.PROP_CHALLENGE, AccountType.PROP,
                AccountPhase.CHALLENGE, AccountTradeMode.DEMO),
            self.make_profile(AccountProfileId.PROP_FUNDED, AccountType.PROP,
                AccountPhase.FUNDED, AccountTradeMode.REAL),
            self.make_profile(AccountProfileId.PERSONAL_REAL, AccountType.REAL,
                AccountPhase.NONE, AccountTradeMode.REAL),
        )
        profiles = profiles + (
            AccountProfile(
                "acct-1", AccountType.DEMO, "Example Firm", "USD",
                "Europe/Berlin", "00:00", 10000, 100, 50,
            ),
        )
        for item in profiles:
            twin, guard = evaluate_account(item, base_snapshot, rules=None)
            decision = TradePermissionGateway().evaluate(
                proposal, profile=item, snapshot=base_snapshot, guard=guard,
                maximum_volume=0.2, rules=None,
            )
            self.assertEqual(decision.status, PermissionStatus.BLOCKED, item.profile_id)
            self.assertEqual(decision.maximum_volume, 0.0, item.profile_id)


class AccountTwinTests(unittest.TestCase):
    def test_daily_and_static_max_drawdown_remaining_use_equity_basis(self):
        twin, guard = evaluate_account(profile(), snapshot(), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertEqual(twin.daily_loss_remaining, 200)
        self.assertEqual(twin.maximum_drawdown_remaining, 700)
        self.assertEqual(twin.open_risk, 100)
        self.assertEqual(twin.available_margin, 8700)
        self.assertEqual(twin.account_survival_status, "HEALTHY")
        self.assertEqual(guard.compliance_status, "PASS_VERIFIED_RULESET")

    def test_balance_basis_excludes_floating_loss_from_daily_limit(self):
        twin, _ = evaluate_account(profile(), snapshot(), rules=rules(
            daily_basis=MeasurementBasis.BALANCE),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertEqual(twin.daily_loss_remaining, 500)

    def test_trailing_drawdown_uses_high_watermark(self):
        twin, _ = evaluate_account(profile(), snapshot(), rules=rules(
            mode=DrawdownMode.TRAILING, max_value=1300),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertEqual(twin.maximum_drawdown_remaining, 500)

    def test_percentage_limits_use_correct_reference(self):
        twin, _ = evaluate_account(profile(), snapshot(), rules=rules(
            daily_kind=LimitKind.PERCENT, daily_value=5,
            max_kind=LimitKind.PERCENT, max_value=10),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertEqual(twin.daily_loss_remaining, 200)
        self.assertEqual(twin.maximum_drawdown_remaining, 700)

    def test_reset_timezone_and_daily_reference_before_reset_block(self):
        twin, guard = evaluate_account(profile(), snapshot(
            daily_reference_at_utc="2026-12-03T22:00:00Z"),
            rules=rules(), evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("daily_reference_missing_or_before_reset", guard.blockers)
        self.assertEqual(twin.rule_compliance_status, "BLOCKED")

    def test_negative_equity_is_reported_as_critical_not_discarded(self):
        twin, guard = evaluate_account(profile(), snapshot(equity=-100),
            rules=rules(), evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("non_positive_equity", guard.blockers)
        self.assertEqual(twin.account_survival_status, "CRITICAL")

    def test_stale_official_rule_review_blocks(self):
        from dataclasses import replace
        old_rules = replace(rules(), retrieved_at_utc="2026-01-01T00:00:00Z")
        _, guard = evaluate_account(profile(), snapshot(), rules=old_rules,
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("ruleset_review_stale_or_future", guard.blockers)

    def test_twin_reports_maximum_position_size_when_inputs_complete(self):
        request = PositionSizeRequest(500, 0.01, 10000, 10, 1000)
        twin, _ = evaluate_account(profile(), snapshot(open_stop_risk=0), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z",
            position_size_request=request, account_risk_cap_pct=2,
            portfolio_remaining_risk=500)
        self.assertEqual(twin.maximum_permitted_position_size, 1.76)

    def test_trailing_high_watermark_below_current_value_blocks(self):
        _, guard = evaluate_account(profile(), snapshot(high_watermark_equity=9600),
            rules=rules(mode=DrawdownMode.TRAILING),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("trailing_high_watermark_below_current_value", guard.blockers)

    def test_missing_trailing_high_watermark_blocks(self):
        _, guard = evaluate_account(profile(), snapshot(high_watermark_equity=None),
            rules=rules(mode=DrawdownMode.TRAILING),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("trailing_high_watermark_missing", guard.blockers)

    def test_unhealthy_connection_blocks_new_risk(self):
        _, guard = evaluate_account(profile(), snapshot(connection_healthy=False),
            rules=rules(), evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("broker_connection_unhealthy", guard.blockers)

    def test_real_account_without_its_own_policy_is_blocked(self):
        real = profile(account_type=AccountType.REAL, ruleset_id=None, firm="Broker")
        real_snapshot = snapshot()
        twin, guard = evaluate_account(real, real_snapshot, rules=None,
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("account_risk_policy_missing", guard.blockers)
        self.assertEqual(twin.account_survival_status, "CRITICAL")

    def test_nonexistent_dst_reset_time_fails_closed(self):
        from dataclasses import replace
        p = replace(profile(), daily_reset_local="02:30")
        r = replace(rules(), daily_reset_local="02:30", retrieved_at_utc="2026-01-01T00:00:00Z", effective_from_utc="2026-01-01T00:00:00Z")
        s = snapshot(as_of_utc="2026-03-29T01:30:00Z",
            daily_reference_at_utc="2026-03-29T01:00:00Z")
        _, guard = evaluate_account(p, s, rules=r,
            evaluation_time_utc="2026-03-29T01:30:05Z", max_rules_age_days=400)
        self.assertIn("daily_reset_dst_ambiguous_or_nonexistent", guard.blockers)

    def test_ambiguous_dst_reset_time_fails_closed(self):
        from dataclasses import replace
        p = replace(profile(), daily_reset_local="02:30")
        r = replace(rules(), daily_reset_local="02:30", retrieved_at_utc="2026-01-01T00:00:00Z", effective_from_utc="2026-01-01T00:00:00Z")
        s = snapshot(as_of_utc="2026-10-25T02:00:00Z",
            daily_reference_at_utc="2026-10-25T01:00:00Z")
        _, guard = evaluate_account(p, s, rules=r,
            evaluation_time_utc="2026-10-25T02:00:05Z", max_rules_age_days=400)
        self.assertIn("daily_reset_dst_ambiguous_or_nonexistent", guard.blockers)

    def test_timezone_reset_mismatch_blocks(self):
        mismatched = rules()
        from dataclasses import replace
        mismatched = replace(mismatched, daily_reset_local="01:00")
        _, guard = evaluate_account(profile(), snapshot(), rules=mismatched,
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("account_timezone_reset_mismatch", guard.blockers)

    def test_missing_evaluation_time_is_fail_closed(self):
        _, guard = evaluate_account(profile(), snapshot(), rules=rules())
        self.assertIn("evaluation_time_missing", guard.blockers)

    def test_future_or_stale_snapshot_is_blocked(self):
        _, guard = evaluate_account(profile(), snapshot(),
            rules=rules(), evaluation_time_utc="2026-12-04T10:01:00Z",
            max_snapshot_age_seconds=10)
        self.assertIn("snapshot_stale_or_future", guard.blockers)

    def test_prop_without_verified_rule_contract_is_blocked(self):
        twin, guard = evaluate_account(profile(), snapshot(), rules=None,
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertIn("prop_rules_unverified", guard.blockers)
        self.assertIsNone(twin.daily_loss_remaining)

    def test_real_account_can_use_its_own_risk_policy(self):
        real = profile(account_type=AccountType.REAL, ruleset_id="rules-v1", firm="Example Prop")
        twin, _ = evaluate_account(real, snapshot(), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        self.assertEqual(twin.daily_loss_remaining, 200)

    def test_duplicate_position_and_account_identity_mismatch_rejected(self):
        pos = PositionRisk("p1", "EURUSD", "USD_RISK", "BUY", 50, 1000)
        with self.assertRaisesRegex(ValueError, "duplicate_position_id"):
            evaluate_account(profile(), snapshot(), rules=rules(),
                positions=(pos, pos), evaluation_time_utc="2026-12-04T10:00:05Z")
        with self.assertRaisesRegex(ValueError, "account_snapshot_identity_mismatch"):
            evaluate_account(profile(), snapshot(account_id="acct-2"), rules=rules(),
                evaluation_time_utc="2026-12-04T10:00:05Z")


class PositionSizingTests(unittest.TestCase):
    def test_dynamic_size_includes_transaction_costs_and_all_remaining_caps(self):
        _, guard = evaluate_account(profile(), snapshot(), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z",
            positions=(PositionRisk("p1", "EURUSD", "USD_RISK", "BUY", 100, 1000),))
        request = PositionSizeRequest(500, 0.01, 100000, 10, 1000,
            volume_step=0.01, minimum_volume=0.01, maximum_volume=10)
        size = calculate_position_size(profile(), snapshot(), guard, request,
            account_risk_cap_pct=1, portfolio_remaining_risk=300)
        # min(500, 97 account risk cap, 300, 200 daily, 700 max DD) - 100 open risk
        self.assertEqual(size, 0.0)

    def test_size_respects_risk_and_free_margin(self):
        _, guard = evaluate_account(profile(), snapshot(open_stop_risk=0), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        request = PositionSizeRequest(500, 0.01, 10000, 10, 1000,
            volume_step=0.01, minimum_volume=0.01, maximum_volume=10)
        size = calculate_position_size(profile(), snapshot(open_stop_risk=0), guard, request,
            account_risk_cap_pct=2, portfolio_remaining_risk=500)
        self.assertEqual(size, 1.76)

    def test_all_cost_components_reduce_position_size(self):
        _, guard = evaluate_account(profile(), snapshot(open_stop_risk=0), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        request = PositionSizeRequest(500, 0.01, 10000, 0, 1000,
            commission_per_lot=5, swap_per_lot=2, spread_cost_per_lot=3,
            slippage_cost_per_lot=4, funding_cost_per_lot=2,
            market_impact_cost_per_lot=4, volume_step=0.01)
        size = calculate_position_size(profile(), snapshot(open_stop_risk=0), guard, request,
            account_risk_cap_pct=2, portfolio_remaining_risk=500)
        self.assertEqual(size, 1.61)

    def test_bad_cost_or_size_inputs_rejected(self):
        with self.assertRaises(ValueError):
            PositionSizeRequest(100, 0, 1, 0, 1).validate()


class PermissionGatewayTests(unittest.TestCase):
    def setUp(self):
        self.profile = profile()
        self.snapshot = snapshot()
        self.rules = rules()
        self.twin, self.guard = evaluate_account(self.profile, self.snapshot,
            rules=self.rules, evaluation_time_utc="2026-12-04T10:00:05Z")
        self.gateway = TradePermissionGateway()
        self.proposal = TradeProposal("order-1", "acct-1", "EURUSD", "BUY",
            0.1, 0.01, 10000, 5, 1000, "USD_RISK", True, True)

    def test_approved_means_human_review_not_execution(self):
        decision = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        self.assertEqual(decision.status, PermissionStatus.APPROVED)
        self.assertTrue(decision.requires_human_approval)

    def test_zero_permitted_volume_is_blocked_not_approved_with_limits(self):
        decision = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0,
            rules=self.rules)
        self.assertEqual(decision.status, PermissionStatus.BLOCKED)
        self.assertEqual(decision.reason, "no_permissible_position_size")

    def test_emergency_lock_blocks_new_order(self):
        self.gateway.set_emergency_lock("acct-1", enabled=True)
        decision = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        self.assertEqual(decision.status, PermissionStatus.EMERGENCY_LOCK)

    def test_gateway_rejects_ruleset_not_pinned_to_account(self):
        from dataclasses import replace
        wrong = replace(self.rules, ruleset_id="other-version")
        decision = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=wrong)
        self.assertEqual(decision.status, PermissionStatus.RULE_UNVERIFIED)
        self.assertEqual(decision.reason, "account_rules_not_pinned_current_or_fresh")

    def test_prop_rules_unverified_blocks(self):
        decision = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=None)
        self.assertEqual(decision.status, PermissionStatus.RULE_UNVERIFIED)

    def test_trigger_waits_and_bad_data_fails_closed(self):
        gateway = TradePermissionGateway()
        no_trigger = TradeProposal(**{**self.proposal.__dict__, "trigger_confirmed": False})
        self.assertEqual(gateway.evaluate(no_trigger, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules).status, PermissionStatus.WAIT)
        gateway = TradePermissionGateway()
        bad_data = TradeProposal(**{**self.proposal.__dict__, "source_data_valid": False})
        self.assertEqual(gateway.evaluate(bad_data, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules).status, PermissionStatus.INSUFFICIENT_DATA)

    def test_funding_and_market_impact_are_bound_into_permission_hash(self):
        first = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        changed = TradeProposal(**{
            **self.proposal.__dict__, "funding_cost_per_lot": 2.0,
            "market_impact_cost_per_lot": 1.0,
        })
        mismatch = self.gateway.evaluate(changed, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        self.assertEqual(first.status, PermissionStatus.APPROVED)
        self.assertEqual(mismatch.status, PermissionStatus.BLOCKED)
        self.assertEqual(mismatch.reason, "duplicate_order_id_payload_mismatch")

    def test_duplicate_order_is_idempotent_and_payload_mismatch_blocks(self):
        first = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        again = self.gateway.evaluate(self.proposal, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        self.assertEqual(first, again)
        changed = TradeProposal(**{**self.proposal.__dict__, "requested_volume": 0.15})
        mismatch = self.gateway.evaluate(changed, profile=self.profile,
            snapshot=self.snapshot, guard=self.guard, maximum_volume=0.2,
            rules=self.rules)
        self.assertEqual(mismatch.status, PermissionStatus.BLOCKED)
        self.assertEqual(mismatch.reason, "duplicate_order_id_payload_mismatch")


class JournalPersistenceTests(unittest.TestCase):
    def test_account_twin_persists_idempotently_to_phase3_journal(self):
        twin, _ = evaluate_account(profile(), snapshot(), rules=rules(),
            evaluation_time_utc="2026-12-04T10:00:05Z")
        with tempfile.TemporaryDirectory() as tmp:
            journal = Phase3Journal.create_new(Path(tmp) / "account.sqlite")
            first = persist_account_twin(journal, twin, actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:06Z",
                event_id="twin-1", idempotency_key="twin-1")
            again = persist_account_twin(journal, twin, actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:06Z",
                event_id="twin-1", idempotency_key="twin-1")
            self.assertEqual(first.event_hash, again.event_hash)
            self.assertEqual(journal.count, 1)
            self.assertTrue(journal.verify())


class MultiAccountAndPayoutTests(unittest.TestCase):
    def test_multi_account_risk_is_gross_and_grouped(self):
        total, groups = aggregate_multi_account_risk(
            {"a": 100, "b": 200, "c": 50},
            correlation_groups={"a": "USD", "b": "USD", "c": "GOLD"})
        self.assertEqual(total, 350)
        self.assertEqual(groups, (("GOLD", 50.0), ("USD", 300.0)))

    def test_payout_is_eligibility_candidate_not_payment_promise(self):
        result = assess_payout_eligibility(rules(), snapshot(),
            now_utc="2026-12-04T10:00:00Z")
        self.assertEqual(result, "ELIGIBILITY_CANDIDATE_SUBJECT_TO_FIRM_CONFIRMATION")

    def test_payout_consistency_rule_blocks(self):
        result = assess_payout_eligibility(rules(), snapshot(best_day_profit=300),
            now_utc="2026-12-04T10:00:00Z")
        self.assertEqual(result, "NOT_ELIGIBLE_CONSISTENCY_RULE")

    def test_emergency_close_is_separate_from_new_order_pause(self):
        state = emergency_protection_state(pause_new_orders=True,
            emergency_close_reviewed=False)
        self.assertTrue(state["new_orders_paused"])
        self.assertFalse(state["emergency_close_reviewed"])
        self.assertFalse(state["automatic_liquidation_enabled"])


if __name__ == "__main__":
    unittest.main()

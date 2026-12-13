import unittest
from datetime import datetime

from mgx.capability_adapters import (
    MarketResearchContext, build_market_capabilities, build_mgx_capabilities, create_mgx_core,
)
from mgx.orchestrator import (
    CapabilityBinding, CanonicalState, MGXCore, MGXCoreError,
    MiedsResearchContext, ResearchRequest,
)
from mgx.gfimac import FusionResult
from mgx.mieds import (
    DataVerdict, EntryMap, Evidence, MarketKind, Opportunity,
    OpportunityScore,
)
from mgx.think_tank import EvidencePacket, Stance, DossierStatus
from mgx.governance_control_plane import WorkflowStatus

ASOF = "2026-12-10T12:00:00Z"


def packet(pid, department, **kwargs):
    values = dict(
        packet_id=pid, department_id=department, specialist_role_id="T01",
        stance=Stance.NEUTRAL, evidence_ids=(f"e-{pid}",),
        source_ids=(f"s-{pid}",), dataset_id="dataset-1",
        as_of_utc=ASOF, quality_status="PASS",
    )
    values.update(kwargs)
    return EvidencePacket(**values)


def request(**kwargs):
    values = dict(
        request_id="req-1", instrument_id="EURUSD", hall_id="H01",
        as_of_utc=ASOF, required_departments=("D01", "D02", "D03"),
        minimum_evidence_packets=3,
    )
    values.update(kwargs)
    return ResearchRequest(**values)


class MGXCoreTests(unittest.TestCase):
    def test_canonical_registry_wires_all_existing_research_and_risk_adapters(self):
        bindings = build_mgx_capabilities()
        by_id = {binding.capability_id: binding for binding in bindings}
        self.assertEqual(
            set(by_id),
            {
                "market_data_quality",
                "news_context",
                "market_structure_research",
                "technical_indicator_research",
                "macro_fundamental_context",
                "portfolio_risk_veto",
                "behavior_risk_veto",
                "strategy_walk_forward_validation",
                "broker_due_diligence",
                "broker_execution_cost_research",
                "quantitative_statistical_research",
                "crypto_asset_identity_and_protocol_research",
            },
        )
        self.assertEqual(len(bindings), len(by_id))
        self.assertEqual(
            {binding.capability_id for binding in bindings
             if binding.department_id == "D10"},
            {"portfolio_risk_veto", "behavior_risk_veto"},
        )
        self.assertEqual(
            {binding.capability_id for binding in bindings
             if binding.department_id == "D11"},
            {"strategy_walk_forward_validation"},
        )
        self.assertEqual(
            {binding.capability_id for binding in bindings
             if binding.department_id == "D09"},
            {"broker_due_diligence"},
        )
        self.assertEqual(
            {binding.capability_id for binding in bindings
             if binding.department_id == "D04"},
            {"broker_execution_cost_research"},
        )
        self.assertEqual(
            {binding.capability_id for binding in bindings
             if binding.department_id == "D02"},
            {"quantitative_statistical_research"},
        )
        self.assertEqual(
            {binding.capability_id for binding in bindings if binding.department_id == "D08"},
            {"crypto_asset_identity_and_protocol_research"},
        )
        self.assertTrue(all(callable(binding.run) for binding in bindings))
        core = create_mgx_core()
        self.assertEqual(core.capability_ids, tuple(sorted(by_id)))
        self.assertIsInstance(core, MGXCore)

    def test_canonical_core_without_operator_snapshots_fails_closed(self):
        core = create_mgx_core()
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, core.capability_ids)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def core(self):
        return MGXCore((
            CapabilityBinding("technical", "D01", lambda req: packet("p1", "D01")),
            CapabilityBinding("macro", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("data", "D03", lambda req: packet("p3", "D03")),
        ))

    def test_one_core_invokes_registered_capabilities_and_returns_no_command(self):
        result = self.core().run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.workflow.status, WorkflowStatus.BLOCKED)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_capability_failure_fails_closed(self):
        core = self.core()
        core.register(CapabilityBinding("broken", "D04", lambda req: (_ for _ in ()).throw(RuntimeError())))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("broken",))
        self.assertEqual(result.capability_failure_codes, (("broken", "RuntimeError"),))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)

    def test_dossier_preserves_sorted_unique_dataset_lineage(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", dataset_id="dataset-z")),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02", dataset_id="dataset-a")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03", dataset_id="dataset-z")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.dossier.dataset_ids, ("dataset-a", "dataset-z"))
        self.assertEqual(result.dossier.packet_count, 3)

    def test_dossier_retains_packet_to_source_and_evidence_lineage(self):
        core = self.core()
        result = core.run_research(request())
        lineage = result.dossier.packet_lineage
        self.assertEqual(tuple(item.packet_id for item in lineage), ("p1", "p2", "p3"))
        self.assertEqual(lineage[0].source_ids, ("s-p1",))
        self.assertEqual(lineage[0].evidence_ids, ("e-p1",))
        self.assertEqual(lineage[0].dataset_id, "dataset-1")
        self.assertEqual(lineage[0].quality_status, "PASS")

    def test_veto_has_priority_and_no_trade(self):
        core = MGXCore((
            CapabilityBinding("risk", "D10", lambda req: packet(
                "p-risk", "D10", specialist_role_id="T15", independent_veto=True,
            )),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertEqual(result.workflow.status, WorkflowStatus.VETOED)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_conflicting_research_is_no_trade(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", stance=Stance.BULLISH)),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02", stance=Stance.BEARISH)),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.CONFLICTED_NO_TRADE)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_core_rejects_packet_that_violates_department_evidence_contract(self):
        core = MGXCore((
            CapabilityBinding("data", "D03", lambda req: packet("p1", "D03", source_ids=())),
        ))
        result = core.run_research(request(
            required_departments=("D03",), minimum_evidence_packets=1,
        ))
        self.assertEqual(result.failed_capabilities, ("data",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_core_rejects_non_pass_packet_quality_before_dossier_acceptance(self):
        core = MGXCore((
            CapabilityBinding("data", "D03", lambda req: packet("p1", "D03", quality_status="STALE")),
        ))
        result = core.run_research(request(
            required_departments=("D03",), minimum_evidence_packets=1,
        ))
        self.assertEqual(result.failed_capabilities, ("data",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_wrong_department_output_is_rejected(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D99")),
        ))
        result = core.run_research(request(minimum_evidence_packets=1))
        self.assertEqual(result.failed_capabilities, ("a",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


    def test_packet_timestamp_mismatch_fails_closed(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", as_of_utc="2026-12-09T12:00:00Z")),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("a",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_duplicate_packet_identity_fails_closed(self):
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("duplicate", "D01")),
            CapabilityBinding("b", "D02", lambda req: packet("duplicate", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request())
        self.assertEqual(result.failed_capabilities, ("b",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_duplicate_capability_id_rejected(self):
        core = MGXCore((CapabilityBinding("a", "D01", lambda req: packet("p1", "D01")),))
        with self.assertRaisesRegex(MGXCoreError, "duplicate_capability_id"):
            core.register(CapabilityBinding("a", "D02", lambda req: packet("p2", "D02")))


    def test_existing_market_quality_and_news_packages_are_wired_through_one_core(self):
        context = MarketResearchContext(
            market_source_id="operator-import:mt5-closed-bars",
            market_dataset_id="local-bars-2026-12-10",
            closed_bars=(
                {"time": datetime.fromisoformat("2026-12-10T11:58:00+00:00").timestamp(),
                 "open": 1.10, "high": 1.11, "low": 1.09, "close": 1.105, "tick_volume": 100},
                {"time": datetime.fromisoformat("2026-12-10T11:59:00+00:00").timestamp(),
                 "open": 1.105, "high": 1.12, "low": 1.10, "close": 1.115, "tick_volume": 110},
            ),
            news_dataset_id="local-news-2026-12-10",
            news_articles=(
                {"id": "article-1", "source": "TEST_SOURCE",
                 "title": "Central bank publishes statement",
                 "summary": "Policy outlook remains uncertain",
                 "currencies": ["EUR", "USD"], "impact": "medium",
                 "published_at": "2026-12-10T11:50:00+00:00"},
            ),
            market_data_max_age_seconds=180,
            expected_interval_seconds=60,
            news_max_age_hours=24,
        )
        req = request(
            required_departments=("D03", "D07"),
            minimum_evidence_packets=2,
            market_context=context,
        )
        result = MGXCore(build_market_capabilities()).run_research(req)
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.dossier.packet_count, 2)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)


    def test_technical_adapter_revalidates_ohlc_before_running_structure_engines(self):
        context = MarketResearchContext(
            market_source_id="operator-import:mt5-closed-bars",
            market_dataset_id="invalid-bars",
            closed_bars=({
                "time": datetime.fromisoformat("2026-12-10T11:59:00+00:00").timestamp(),
                "open": 1.10, "high": 1.09, "low": 1.08, "close": 1.095,
            },),
            news_dataset_id="unused-news",
            news_articles=(),
            market_data_max_age_seconds=180,
            expected_interval_seconds=60,
        )
        from mgx.technical_capability_adapters import build_technical_capabilities
        request_value = request(
            required_departments=("D01",), minimum_evidence_packets=1,
            market_context=context,
        )
        with self.assertRaisesRegex(ValueError, "technical_market_data_quality_failed"):
            build_technical_capabilities()[0].run(request_value)


    def test_technical_adapter_rejects_boolean_volume(self):
        context = MarketResearchContext(
            market_source_id="operator-import:mt5-closed-bars",
            market_dataset_id="invalid-volume",
            closed_bars=({
                "time": datetime.fromisoformat("2026-12-10T11:59:00+00:00").timestamp(),
                "open": 1.10, "high": 1.12, "low": 1.09, "close": 1.115,
                "volume": True,
            },),
            news_dataset_id="unused-news",
            news_articles=(),
            market_data_max_age_seconds=180,
            expected_interval_seconds=60,
        )
        from mgx.technical_capability_adapters import build_technical_capabilities
        request_value = request(
            required_departments=("D01",), minimum_evidence_packets=1,
            market_context=context,
        )
        with self.assertRaisesRegex(ValueError, "technical_market_data_quality_failed:negative_or_invalid_tick_volume"):
            build_technical_capabilities()[0].run(request_value)

    def test_market_quality_adapter_rejects_missing_volume(self):
        context = MarketResearchContext(
            market_source_id="operator-import:mt5-closed-bars",
            market_dataset_id="missing-volume-bars",
            closed_bars=({
                "time": datetime.fromisoformat("2026-12-10T11:59:00+00:00").timestamp(),
                "open": 1.10, "high": 1.12, "low": 1.09, "close": 1.115,
            },),
            news_dataset_id="unused-news",
            news_articles=(),
            market_data_max_age_seconds=180,
            expected_interval_seconds=60,
        )
        request_value = request(market_context=context)
        packet_value = build_market_capabilities()[0].run(request_value)
        self.assertEqual(packet_value.quality_status, "FAIL")
        self.assertIn("row_0_missing_volume", packet_value.limitations)

    def test_market_quality_rejects_non_finite_extra_evidence_metadata(self):
        context = MarketResearchContext(
            market_source_id="operator-import:mt5-closed-bars",
            market_dataset_id="non-finite-metadata",
            closed_bars=({
                "time": datetime.fromisoformat("2026-12-10T11:59:00+00:00").timestamp(),
                "open": 1.10, "high": 1.12, "low": 1.09, "close": 1.115,
                "tick_volume": 100, "source_quality_score": float("nan"),
            },),
            news_dataset_id="unused-news",
            news_articles=(),
            market_data_max_age_seconds=180,
            expected_interval_seconds=60,
        )
        with self.assertRaises(ValueError):
            build_market_capabilities()[0].run(request(market_context=context))

    def test_market_capability_bindings_fail_closed_without_operator_context(self):
        result = MGXCore(build_market_capabilities()).run_research(
            request(required_departments=("D03", "D07"), minimum_evidence_packets=2)
        )
        self.assertEqual(
            result.failed_capabilities,
            ("market_data_quality", "news_context"),
        )
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_empty_registry_does_not_create_decision(self):
        result = MGXCore().run_research(request())
        self.assertEqual(result.dossier.status, DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)


    def mieds_context(self, **overrides):
        evidence = Evidence(
            "evidence-1", "technical", "descriptive structure evidence",
            ("source-1",), ASOF, "M5", DataVerdict.PASS,
        )
        entry_map = EntryMap(
            "BUY", 1.1000, 1.1010, 1.1005, 1.1008, 1.0990,
            (1.1030,), 0.0001, "2026-12-10T12:05:00Z", (2.4,),
        )
        opportunity = Opportunity(
            "opp-1", "EURUSD", MarketKind.SPOT_FX, "BUY", "strategy-1",
            "BREAKOUT", ASOF, DataVerdict.PASS, entry_map,
            OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
            (evidence,), (), ("close_below_invalidation",), "BULLISH",
            "M5", "LOW", "GOOD", "APPROVED", "APPROVED",
        )
        values = dict(
            context_id="mieds-context-1",
            source_id="operator-import:mieds-review",
            dataset_id="mieds-snapshot-1",
            as_of_utc=ASOF,
            opportunities=(opportunity,),
            trigger_confirmations=(("opp-1", True),),
            source_health_states=(("source-1", "RECENT_SUCCESS_REPORTED"),),
            surveillance_states=(("opp-1", "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"),),
            session_open_states=(("opp-1", True),),
            material_conflicts=(),
            max_age_seconds=300,
            gfimac_evidence_hash="a" * 64,
            gfimac_fusion_result=FusionResult(("evidence-1",), (), (), (), "VALID", "a" * 64),
            snapshot_record_ids=("evidence-1",),
            source_revisions=(("source-1", 1),),
            counter_evidence_reviewed=True,
            reviewer_ref="reviewer:test",
            human_review_required=True,
            execution_allowed=False,
        )
        values.update(overrides)
        return MiedsResearchContext(**values)



    def test_mieds_requires_typed_gfimac_fusion_result(self):
        context = self.mieds_context(gfimac_fusion_result=None)
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_gfimac_fusion_result_missing_or_invalid")

    def test_mieds_gfimac_fusion_hash_must_match(self):
        context = self.mieds_context(
            gfimac_fusion_result=FusionResult(("evidence-1",), (), (), (), "VALID", "b" * 64)
        )
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_gfimac_fusion_hash_mismatch")
        self.assertEqual(result.workflow.status, WorkflowStatus.BLOCKED)
        self.assertEqual(result.workflow.reason, "mieds_post_evidence_gate_no_trade")

    def test_mieds_gfimac_conflicted_fusion_fails_closed(self):
        context = self.mieds_context(
            gfimac_fusion_result=FusionResult(("evidence-1",), (), (), (), "CONFLICTED", "a" * 64)
        )
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_gfimac_fusion_not_acceptable")


    def test_mieds_snapshot_records_must_be_accepted_by_gfimac(self):
        context = self.mieds_context(
            gfimac_fusion_result=FusionResult(("other-evidence",), (), (), (), "VALID", "a" * 64)
        )
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_snapshot_not_accepted_by_gfimac")

    def test_mieds_gfimac_manifest_missing_fails_closed(self):
        context = self.mieds_context(gfimac_evidence_hash=None)
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_gfimac_evidence_hash_missing")

    def test_mieds_gfimac_manifest_must_cover_evidence_sources(self):
        context = self.mieds_context(source_revisions=(("other-source", 1),))
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_scan_failed_closed:ValueError")

    def test_mieds_counter_evidence_review_is_mandatory(self):
        context = self.mieds_context(counter_evidence_reviewed=False)
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_counter_evidence_review_missing")

    def test_mieds_candidate_is_only_human_review_and_never_a_command(self):
        req = request(mieds_context=self.mieds_context())
        result = self.core().run_research(req)
        self.assertEqual(result.mieds_result.status, "CANDIDATE_FOR_HUMAN_REVIEW")
        self.assertEqual(result.mieds_result.candidate_ids, ("opp-1",))
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)
        self.assertFalse(result.mieds_result.execution_allowed)
        self.assertIsNone(result.mieds_result.command)

    def test_mieds_replay_is_deterministic(self):
        context = self.mieds_context()
        first = self.core().run_research(request(mieds_context=context)).mieds_result
        second = self.core().run_research(request(mieds_context=context)).mieds_result
        self.assertEqual(first.context_digest, second.context_digest)
        self.assertEqual(first.report, second.report)

    def test_required_missing_mieds_context_fails_closed(self):
        result = self.core().run_research(request(require_mieds_context=True))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertIn("mieds_post_evidence", result.failed_capabilities)
        self.assertEqual(result.mieds_result.reason, "required_mieds_context_missing")
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)

    def test_mieds_asof_mismatch_fails_closed(self):
        context = self.mieds_context(as_of_utc="2026-12-10T11:59:00Z")
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_context_asof_mismatch")
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_mieds_missing_source_health_waits(self):
        context = self.mieds_context(source_health_states=())
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "WAIT")
        self.assertEqual(result.mieds_result.report.waiting_for_confirmation[0].reason,
                         "source_health_status_missing")

    def test_mieds_missing_trigger_waits(self):
        context = self.mieds_context(trigger_confirmations=())
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "WAIT")
        self.assertEqual(result.mieds_result.report.waiting_for_confirmation[0].reason,
                         "entry_trigger_not_confirmed")

    def test_mieds_surveillance_veto_waits(self):
        context = self.mieds_context(
            surveillance_states=(("opp-1", "PATTERN_FLAGGED"),),
        )
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "WAIT")
        self.assertIn("surveillance_gate:PATTERN_FLAGGED",
                      result.mieds_result.report.waiting_for_confirmation[0].reason)

    def test_mieds_material_conflict_waits(self):
        context = self.mieds_context(material_conflicts=("opp-1",))
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "WAIT")
        self.assertEqual(result.mieds_result.report.waiting_for_confirmation[0].reason,
                         "material_evidence_conflict")


    def test_mieds_future_evidence_fails_closed(self):
        evidence = Evidence(
            "evidence-1", "technical", "descriptive structure evidence",
            ("source-1",), "2026-12-10T12:10:00Z", "M5", DataVerdict.PASS,
        )
        context = self.mieds_context()
        opportunity = context.opportunities[0]
        stale_opportunity = Opportunity(
            opportunity.opportunity_id, opportunity.instrument_id, opportunity.market_kind,
            opportunity.direction, opportunity.strategy_id, opportunity.setup_type,
            opportunity.as_of_utc, opportunity.data_verdict, opportunity.entry_map,
            opportunity.score, (evidence,), opportunity.contradictory_evidence,
            opportunity.invalidation_conditions, opportunity.higher_timeframe_bias,
            opportunity.entry_timeframe, opportunity.news_risk,
            opportunity.execution_quality, opportunity.risk_gate, opportunity.prop_gate,
        )
        context = self.mieds_context(opportunities=(stale_opportunity,))
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.mieds_result.reason, "mieds_evidence_timestamp_in_future")

    def test_mieds_supporting_evidence_missing_waits(self):
        context = self.mieds_context()
        opportunity = context.opportunities[0]
        empty_opportunity = Opportunity(
            opportunity.opportunity_id, opportunity.instrument_id, opportunity.market_kind,
            opportunity.direction, opportunity.strategy_id, opportunity.setup_type,
            opportunity.as_of_utc, opportunity.data_verdict, opportunity.entry_map,
            opportunity.score, (), opportunity.contradictory_evidence,
            opportunity.invalidation_conditions, opportunity.higher_timeframe_bias,
            opportunity.entry_timeframe, opportunity.news_risk,
            opportunity.execution_quality, opportunity.risk_gate, opportunity.prop_gate,
        )
        context = self.mieds_context(opportunities=(empty_opportunity,))
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "WAIT")
        self.assertEqual(result.mieds_result.reason, "mieds_supporting_evidence_missing")

    def test_mieds_session_snapshot_must_cover_every_opportunity(self):
        context = self.mieds_context(session_open_states=())
        result = self.core().run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "NO_TRADE")
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_existing_core_risk_veto_overrides_mieds_candidate(self):
        context = self.mieds_context()
        core = MGXCore((
            CapabilityBinding("a", "D01", lambda req: packet("p1", "D01", independent_veto=True)),
            CapabilityBinding("b", "D02", lambda req: packet("p2", "D02")),
            CapabilityBinding("c", "D03", lambda req: packet("p3", "D03")),
        ))
        result = core.run_research(request(mieds_context=context))
        self.assertEqual(result.mieds_result.status, "CANDIDATE_FOR_HUMAN_REVIEW")
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)


    def test_research_request_rejects_naive_timestamp(self):
        with self.assertRaisesRegex(MGXCoreError, "research_asof_must_be_utc"):
            self.core().run_research(request(as_of_utc="2026-12-10T12:00:00"))

    def test_research_request_rejects_malformed_timestamp(self):
        with self.assertRaisesRegex(MGXCoreError, "research_asof_must_be_iso8601_utc"):
            self.core().run_research(request(as_of_utc="not-a-timestamp"))

    def test_research_request_rejects_non_utc_timestamp(self):
        with self.assertRaisesRegex(MGXCoreError, "research_asof_must_be_utc"):
            self.core().run_research(request(as_of_utc="2026-12-10T12:00:00+02:00"))

    def test_research_request_rejects_boolean_minimum_packet_count(self):
        with self.assertRaisesRegex(MGXCoreError, "minimum_evidence_packets_must_be_positive_integer"):
            self.core().run_research(request(minimum_evidence_packets=True))

    def test_research_request_rejects_non_tuple_required_departments(self):
        with self.assertRaisesRegex(MGXCoreError, "required_departments_must_be_unique_text_tuple"):
            self.core().run_research(request(required_departments=["D01", "D02"]))


if __name__ == "__main__":
    unittest.main()

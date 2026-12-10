"""Evidence-backed MGX cross-module integration registry.

This registry describes source-level call paths, not runtime deployment or
production readiness. Every endpoint is checked against the repository AST.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class IntegrationEdge:
    edge_id: str
    producer: str
    consumer: str
    evidence: tuple[str, ...]
    status: str
    boundary: str
    test_paths: tuple[str, ...] = ()
    test_cases: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class IntegrationGap:
    gap_id: str
    area: str
    status: str
    evidence: tuple[str, ...]
    blocker: str


INTEGRATION_EDGES = (
    IntegrationEdge(
        "provider_batch_to_phase3",
        "mgx.provider_adapter:ProviderBatch",
        "mgx.integrated_store:MGXIntegratedStore.ingest_provider_batch",
        ("mgx.integrated_store:MGXIntegratedStore.validate_provider_batch",
         "mgx.phase3_runtime:Phase3Journal.append",
         "mgx.mt5_ohlc_ingest:build_provider_batch_from_closed_ohlc_csv"),
        "SOURCE_CONNECTED_LOCAL_FILE_INPUT",
        "Caller-supplied normalized batches and the canonical strict MT5 schema-v2 importer only; source must already be reviewed. No network fetch, polling, source registration, health promotion or claim of complete historical coverage.",
        ("mgx/tests/test_provider_batch_integrated.py", "mgx/tests/test_mt5_ohlc_ingest.py"),
        (("mgx/tests/test_provider_batch_integrated.py", "test_validated_batch_is_persisted_idempotently_without_claiming_source_health"),
         ("mgx/tests/test_mt5_ohlc_ingest.py", "test_canonical_importer_builds_reviewed_gfimac_provider_batch"),
         ("mgx/tests/test_mt5_ohlc_ingest.py", "test_canonical_importer_batch_persists_without_claiming_source_health")),
    ),
    IntegrationEdge(
        "phase3_replay_to_gfimac",
        "mgx.integrated_store:MGXIntegratedStore.load_provider_records",
        "mgx.integrated_store:MGXIntegratedStore.fuse_persisted_gfimac_evidence",
        ("mgx.integrated_store:MGXIntegratedStore.gfimac_snapshot_details",
         "mgx.integrated_store:MGXIntegratedStore.fuse_evidence",
         "mgx.gfimac:fuse_evidence"),
        "SOURCE_CONNECTED",
        "Point-in-time replay requires registered source revision, accepted batch and source-health gates.",
        ("mgx/tests/test_provider_batch_integrated.py", "mgx/tests/test_source_registry_gfimac_e2e.py"),
        (("mgx/tests/test_provider_batch_integrated.py", "test_persisted_provider_records_replay_through_strict_gfimac_health_gate"),
         ("mgx/tests/test_source_registry_gfimac_e2e.py", "test_missing_source_health_snapshot_fails_closed")),
    ),
    IntegrationEdge(
        "persisted_evidence_to_technical_hypothesis",
        "mgx.persisted_evidence_intake:build_persisted_evidence_snapshot",
        "mgx.technical_research_pipeline:discover_persisted_structure_hypotheses",
        ("mgx.technical_hypothesis_generator:generate_structure_hypotheses",
         "mgx.structural_hypothesis:generate_structural_hypotheses_from_snapshot"),
        "SOURCE_CONNECTED",
        "Only persisted, fused OHLC and confirmed structure hypotheses; no entry, stop, target or trade permission.",
        ("mgx/tests/test_technical_research_pipeline.py",),
        (("mgx/tests/test_technical_research_pipeline.py", "test_discovery_reads_persisted_store_and_fuses_before_hypothesis_generation"),),
    ),
    IntegrationEdge(
        "technical_hypothesis_to_omnibrain_c09_c10",
        "mgx.technical_research_pipeline:discover_persisted_structure_hypotheses",
        "mgx.unified_integration:plan_fx_candle_research_from_store",
        ("mgx.omnibrain_runtime:OmniBrainCoordinator.plan_research",
         "mgx.omnibrain_runtime:OmniBrainCoordinator.record_desk_output",
         "mgx.omnibrain_runtime:OmniBrainCoordinator.update_desk_status"),
        "SOURCE_CONNECTED_FAIL_CLOSED",
        "C09 and C10 receive only run-bound persisted GFIMAC evidence from the same fusion snapshot. C09 records pivot/structure hypotheses; C10 records bounded order-block research. Each desk completes only when the snapshot and its report pass their gates; otherwise it is BLOCKED. C10 is only a partial SMC capability: no liquidity sweep, order-flow, entry levels, autonomous agent or execution authority."",
        ("mgx/tests/test_technical_research_pipeline.py", "mgx/tests/test_unified_integration.py"),
        (("mgx/tests/test_technical_research_pipeline.py", "test_discovery_reads_persisted_store_and_fuses_before_hypothesis_generation"),
         ("mgx/tests/test_unified_integration.py", "test_persisted_candle_research_completes_c09_and_c10_with_run_bound_evidence"),
         ("mgx/tests/test_unified_integration.py", "test_blocked_persisted_candle_snapshot_blocks_c09_and_c10_without_fake_output")),
    ),
    IntegrationEdge(
        "analyst_hypothesis_to_mieds",
        "mgx.technical_research_pipeline:assemble_structure_hypothesis_for_mieds",
        "mgx.mieds_opportunity_builder:assemble_persisted_opportunity",
        ("mgx.integrated_store:MGXIntegratedStore.scan_opportunities",
         "mgx.mieds_opportunity_builder:persist_opportunity_assembly"),
        "SOURCE_CONNECTED_HUMAN_INPUT",
        "Analyst supplies opportunity, price/risk fields, evidence selection, counter-review and trigger confirmation.",
        ("mgx/tests/test_mieds_opportunity_builder.py", "mgx/tests/test_technical_research_pipeline.py"),
        (("mgx/tests/test_technical_research_pipeline.py", "test_hypothesis_is_bound_to_persisted_mieds_evidence_and_scanned"),
         ("mgx/tests/test_mieds_opportunity_builder.py", "test_binds_only_snapshot_records_and_preserves_counter_case")),
    ),
    IntegrationEdge(
        "mieds_to_financial_research_gate",
        "mgx.integrated_store:MGXIntegratedStore.evaluate_research_pipeline",
        "mgx.research_pipeline:evaluate_research_pipeline",
        ("mgx.integrated_store:MGXIntegratedStore.scan_opportunities",
         "mgx.pre_trade_council:evaluate_pre_trade_council_envelope"),
        "SOURCE_CONNECTED_FAIL_CLOSED",
        "IntegratedStore requires typed strategy-validation and pre-trade council envelopes; review only, no execution.",
        ("mgx/tests/test_research_pipeline.py", "mgx/tests/test_integrated_store.py"),
        (("mgx/tests/test_integrated_store.py", "test_integrated_store_blocks_candidate_without_typed_strategy_and_council_reviews"),
         ("mgx/tests/test_research_pipeline.py", "test_missing_strategy_report_fails_closed_when_required")),
    ),
    IntegrationEdge(
        "account_survival_to_research_gate",
        "mgx.integrated_store:MGXIntegratedStore.evaluate_account_research_pipeline",
        "mgx.research_pipeline:evaluate_research_pipeline",
        ("mgx.account_survival:evaluate_account",
         "mgx.account_survival:TradePermissionGateway"),
        "SOURCE_CONNECTED_FAIL_CLOSED",
        "Account snapshot, source lineage and applicable rule evidence are mandatory; account veto precedes research disposition.",
        ("mgx/tests/test_account_research_pipeline.py",),
        (("mgx/tests/test_account_research_pipeline.py", "test_account_drawdown_veto_precedes_financial_research_gate"),
         ("mgx/tests/test_account_research_pipeline.py", "test_healthy_verified_account_reaches_human_review_only")),
    ),
    IntegrationEdge(
        "phase2_services_to_phase3_journal",
        "mgx.phase2_services:aggregate_exposures",
        "mgx.phase2_orchestrator:Phase2JournaledOrchestrator._persist",
        ("mgx.phase2_journal_bridge:record_phase2_result",
         "mgx.phase3_runtime:Phase3Journal.append"),
        "SOURCE_CONNECTED",
        "Local sequential persistence; producer and journal are not a distributed transaction.",
        ("mgx/tests/test_phase2_orchestrator.py",),
        (("mgx/tests/test_phase2_orchestrator.py", "test_six_real_phase2_producers_are_journaled"),),
    ),
    IntegrationEdge(
        "omnibrain_research_to_phase3_journal",
        "mgx.omnibrain_runtime:OmniBrainCoordinator.plan_research",
        "mgx.phase3_runtime:Phase3Journal.append",
        ("mgx.omnibrain_runtime:OmniBrainCoordinator.record_desk_output",
         "mgx.omnibrain_runtime:OmniBrainCoordinator.record_forecast"),
        "SOURCE_CONNECTED_HUMAN_ORCHESTRATED",
        "Routes work and validates provenance; does not run LLMs or autonomous research agents.",
        ("mgx/tests/test_omnibrain_runtime.py", "mgx/tests/test_unified_integration.py"),
        (("mgx/tests/test_omnibrain_runtime.py", "test_forex_plan_routes_relevant_desks_and_mandatory_controls"),
         ("mgx/tests/test_omnibrain_runtime.py", "test_plan_is_idempotent"),
         ("mgx/tests/test_omnibrain_runtime.py", "test_desk_output_rejects_evidence_outside_research_run"),
         ("mgx/tests/test_unified_integration.py", "test_unbound_historical_desk_output_cannot_complete_coverage")),
    ),
    IntegrationEdge(
        "persisted_evidence_to_market_board",
        "mgx.market_board_service:build_persisted_market_board",
        "mgx.persisted_evidence_intake:build_persisted_evidence_snapshot",
        ("mgx.market_intelligence_board:build_market_board",),
        "SOURCE_CONNECTED",
        "Requires explicit instruments and freshness policies; does not fetch live feeds.",
        ("mgx/tests/test_market_board_service.py",),
        (("mgx/tests/test_market_board_service.py", "test_builds_board_from_real_sqlite_provider_journal"),),
    ),
    IntegrationEdge(
        "local_quote_journal_to_live_report",
        "mgx.phase3_runtime:Phase3Journal.append",
        "mgx.live_reports:build_live_market_report",
        ("mgx.live_reports:build_live_market_report",),
        "SOURCE_CONNECTED_LIMITED",
        "Latest quote snapshots only; not OHLC history, tick tape, chart geometry, news impact or trade permission.",
        ("mgx/tests/test_live_reports.py",),
        (("mgx/tests/test_live_reports.py", "test_fresh_quotes_reported_with_spread_and_execution_locked"),),
    ),
    IntegrationEdge(
        "phase3_mieds_to_omnibrain_unified_research",
        "mgx.phase3_runtime:Phase3Journal.append",
        "mgx.unified_integration:plan_fx_research_from_mt5",
        ("mgx.mieds:load_quotes_from_phase3_journal",
         "mgx.omnibrain_runtime:OmniBrainCoordinator.plan_research"),
        "SOURCE_CONNECTED_LIMITED",
        "One validated FX spot instrument per run; requires explicit local feed contracts and Phase 3 journal evidence. It does not invoke autonomous agents or authorize execution.",
        ("mgx/tests/test_unified_integration.py",),
        (("mgx/tests/test_unified_integration.py", "test_validated_mieds_quote_enters_omnibrain_plan"),
         ("mgx/tests/test_unified_integration.py", "test_chart_desk_stays_pending_without_ohlc_evidence")),
    ),
    IntegrationEdge(
        "omnibrain_gated_decision_to_phase3_journal",
        "mgx.unified_integration:finalize_mgx_research_decision",
        "mgx.phase3_runtime:Phase3Journal.append",
        ("mgx.financial_intelligence_architecture:evaluate_research_gate",
         "mgx.financial_intelligence_architecture:assert_no_execution_authority"),
        "SOURCE_CONNECTED_HUMAN_REVIEW_ONLY",
        "Final decision is bound to the exact research run, data hash and evidence lineage; every assigned desk must complete. Risk/prop vetoes fail closed and execution remains disabled.",
        ("mgx/tests/test_unified_integration.py",),
        (("mgx/tests/test_unified_integration.py", "test_canonical_decision_is_persisted_but_not_execution_authorized"),
         ("mgx/tests/test_unified_integration.py", "test_missing_desk_outputs_force_wait_even_with_valid_gate_packet"),
         ("mgx/tests/test_unified_integration.py", "test_risk_or_prop_veto_forces_no_trade"),
         ("mgx/tests/test_unified_integration.py", "test_candidate_wait_and_no_trade_never_become_review_ready")),
    )
)


INTEGRATION_GAPS = (
    IntegrationGap(
        "licensed_live_provider",
        "External market data",
        "NOT_CONNECTED",
        ("mgx.provider_adapter:ReadOnlyProviderAdapter", "mgx.integrated_store:MGXIntegratedStore.ingest_provider_batch"),
        "Contracts and offline ingestion exist; no licensed provider adapter or network fetch is connected.",
    ),
    IntegrationGap(
        "persistent_scheduler",
        "Continuous ingestion and refresh",
        "NOT_IMPLEMENTED",
        ("mgx.integrated_store:MGXIntegratedStore.ingest_provider_batch",),
        "Ingestion is caller-driven; no persistent scheduler or always-on runtime is established.",
    ),
    IntegrationGap(
        "autonomous_ai_desks",
        "OMNIBRAIN agent execution",
        "NOT_IMPLEMENTED",
        ("mgx.omnibrain_runtime:OmniBrainCoordinator.record_desk_output",),
        "Desk outputs are supplied by callers; role contracts do not prove deployed autonomous agents.",
    ),
    IntegrationGap(
        "full_research_to_ea_runtime",
        "Research engines to MT5 EA",
        "NOT_PROVEN",
        ("mgx.research_pipeline:evaluate_research_pipeline", "mt5/Experts/MGX_Risk_Manager.mq5:OnTick"),
        "A typed, authenticated and terminal-tested gateway from all research engines to the EA is not established.",
    ),
    IntegrationGap(
        "terminal_validation",
        "MetaEditor and MT5 validation",
        "NOT_AVAILABLE_IN_CI",
        ("mt5/Experts/MGX_Risk_Manager.mq5:OnTick",),
        "No MetaEditor compile, EX5 artifact, Strategy Tester report or broker forward-test evidence is represented by Python CI.",
    ),
)


def _symbol_exists(tree: ast.Module, dotted_name: str) -> bool:
    parts = dotted_name.split(".")
    nodes = tree.body
    for index, part in enumerate(parts):
        found = next((node for node in nodes
                      if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                      and node.name == part), None)
        if found is None:
            return False
        if index < len(parts) - 1:
            if not isinstance(found, ast.ClassDef):
                return False
            nodes = found.body
    return True


def validate_integration_registry(root: str | Path | None = None) -> tuple[str, ...]:
    repo_root = Path(root).resolve() if root is not None else Path(__file__).resolve().parents[1]
    errors: list[str] = []
    seen: set[str] = set()
    parsed: dict[str, ast.Module] = {}

    references = []
    for edge in INTEGRATION_EDGES:
        if edge.edge_id in seen:
            errors.append("duplicate_edge_id:" + edge.edge_id)
        seen.add(edge.edge_id)
        references.extend((edge.producer, edge.consumer, *edge.evidence))
        for test_path in edge.test_paths:
            path = repo_root / test_path
            if not path.is_file():
                errors.append("missing_test_path:" + test_path)
                continue
            try:
                test_tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (OSError, UnicodeError, SyntaxError):
                errors.append("unreadable_test_path:" + test_path)
                continue
            if not any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
                for node in ast.walk(test_tree)
            ):
                errors.append("no_test_functions:" + test_path)
        for test_path, test_name in edge.test_cases:
            path = repo_root / test_path
            if not path.is_file():
                errors.append("missing_test_case_path:" + test_path)
                continue
            try:
                test_tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (OSError, UnicodeError, SyntaxError):
                errors.append("unreadable_test_case_path:" + test_path)
                continue
            if not any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == test_name
                for node in ast.walk(test_tree)
            ):
                errors.append("missing_test_case:" + test_path + ":" + test_name)
    for gap in INTEGRATION_GAPS:
        if gap.gap_id in seen:
            errors.append("duplicate_registry_id:" + gap.gap_id)
        seen.add(gap.gap_id)
        references.extend(gap.evidence)

    for reference in sorted(set(references)):
        if ":" not in reference:
            errors.append("invalid_reference:" + reference)
            continue
        module, symbol = reference.split(":", 1)
        if module.startswith("mt5/"):
            path = repo_root / module
            if not path.is_file():
                errors.append("missing_evidence_path:" + reference)
                continue
            try:
                source = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                errors.append("unreadable_evidence_path:" + reference)
                continue
            if not re.search(r"\b" + re.escape(symbol) + r"\s*\(", source):
                errors.append("missing_symbol:" + reference)
            continue
        path = repo_root.joinpath(*module.split(".")).with_suffix(".py")
        if not path.is_file():
            errors.append("missing_module:" + module)
            continue
        try:
            tree = parsed.setdefault(module, ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        except (OSError, UnicodeError, SyntaxError):
            errors.append("unreadable_module:" + module)
            continue
        if not _symbol_exists(tree, symbol):
            errors.append("missing_symbol:" + reference)
    return tuple(sorted(errors))

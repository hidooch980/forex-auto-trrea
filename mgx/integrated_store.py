"""Single-file local composition for Phase 3 and persistent source-health journals.

Both append-only journals share one SQLite database file and can therefore be
snapshotted and restored as one consistent backup set. This remains offline
storage, not authenticated identity or production-grade external immutability.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import os
import os
import re
from pathlib import Path
import shutil
import sqlite3
import tempfile

from mgx.phase3_runtime import Phase3Journal, Phase3StoreError
from mgx.source_health import PersistentSourceRegistry, SourceHealthError


@dataclass(frozen=True)
class ProviderIngestResult:
    validation: object
    persisted: bool
    event: object | None


class IntegratedStoreError(ValueError):
    """Invalid integrated journal or backup state."""


@dataclass(frozen=True)
class IntegratedBackupReport:
    path: str
    phase3_event_count: int
    phase3_head_hash: str
    source_event_count: int
    source_head_hash: str
    both_chains_valid: bool


@dataclass(frozen=True)
class PersistedResearchRankingResult:
    report: object
    event: object
    source_revisions: tuple[tuple[str, int], ...]
    source_health_states: tuple[tuple[str, str], ...]


class MGXIntegratedStore:
    """Place Phase 3 and source-health append-only journals in one SQLite file."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise IntegratedStoreError("file_backed_integrated_store_required")
        try:
            self.phase3 = Phase3Journal(path)
            self.sources = PersistentSourceRegistry(path)
            if not self.verify():
                raise IntegratedStoreError("integrated_journal_integrity_failed")
        except (Phase3StoreError, SourceHealthError, sqlite3.Error) as exc:
            raise IntegratedStoreError("integrated_store_missing_or_invalid") from exc

    @classmethod
    def create_new(cls, path: str | Path) -> "MGXIntegratedStore":
        """Explicitly bootstrap both journals in a brand-new shared database."""
        target = Path(path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        except FileExistsError as exc:
            raise IntegratedStoreError("integrated_store_already_exists_refusing_reinitialize") from exc
        os.close(fd)
        Phase3Journal._bootstrap_on_existing_file(target)
        PersistentSourceRegistry._bootstrap_on_existing_file(target)
        return cls(target)

    def verify(self) -> bool:
        return self.phase3.verify() and self.sources.verify()

    def gfimac_snapshot(self, *, as_of_utc: str):
        """Return source contracts and health states from one verified point-in-time snapshot."""
        return self.sources.gfimac_snapshot(as_of_utc=as_of_utc)

    def fuse_evidence(self, records, *, as_of_utc: str, **options):
        """Run GFIMAC fusion with the registry and health map from one snapshot.

        Snapshot inputs are owned by this store and cannot be overridden by
        caller-supplied registries or health maps.
        """
        forbidden = {"source_registry", "source_health_by_id", "require_source_health"}
        if forbidden.intersection(options):
            raise IntegratedStoreError("gfimac_snapshot_inputs_are_store_managed")
        from mgx.gfimac import fuse_evidence

        registry, health = self.gfimac_snapshot(as_of_utc=as_of_utc)
        return fuse_evidence(
            records, as_of_utc=as_of_utc, source_registry=registry,
            source_health_by_id=health, require_source_health=True, **options,
        )

    def scan_opportunities(self, opportunities, *, now_utc: str, **options):
        """Run MIEDS with the source-health map from one verified point-in-time snapshot."""
        forbidden = {"source_health_state_by_id", "require_source_health", "defer_account_risk_gate", "surveillance_state_by_opportunity"}
        if forbidden.intersection(options):
            raise IntegratedStoreError("mieds_source_health_surveillance_and_account_gate_inputs_are_store_managed")
        from mgx.mieds import scan_opportunities

        _, health = self.gfimac_snapshot(as_of_utc=now_utc)
        return scan_opportunities(
            opportunities, now_utc=now_utc, source_health_state_by_id=health,
            require_source_health=True, surveillance_state_by_opportunity={}, **options,
        )

    def _scan_account_gate_opportunities(self, opportunities, *, now_utc: str, **options):
        """Internal scanner path: defer pending risk labels only before mandatory Account Survival."""
        forbidden = {"source_health_state_by_id", "require_source_health", "defer_account_risk_gate", "surveillance_state_by_opportunity"}
        if forbidden.intersection(options):
            raise IntegratedStoreError("account_gate_surveillance_and_risk_inputs_are_store_managed")
        from mgx.mieds import scan_opportunities

        _, health = self.gfimac_snapshot(as_of_utc=now_utc)
        return scan_opportunities(
            opportunities, now_utc=now_utc, source_health_state_by_id=health,
            require_source_health=True, surveillance_state_by_opportunity={},
            defer_account_risk_gate=True, **options,
        )

    def gfimac_snapshot_details(self, *, as_of_utc: str):
        """Return one atomic source contract, health and revision snapshot."""
        return self.sources.gfimac_snapshot_details(as_of_utc=as_of_utc)

    def evaluate_research_pipeline(
        self, opportunities, *, now_utc: str, trigger_confirmations,
        fusion_by_opportunity_id, research_packets_by_opportunity_id,
        strategy_validation_reports=None, pre_trade_council_envelopes=None,
        **scan_options,
    ):
        """Run store-gated discovery with mandatory typed strategy and council reviews."""
        from collections.abc import Mapping
        from mgx.research_pipeline import evaluate_research_pipeline

        if strategy_validation_reports is None:
            strategy_validation_reports = {}
        if pre_trade_council_envelopes is None:
            pre_trade_council_envelopes = {}
        if not isinstance(strategy_validation_reports, Mapping):
            raise IntegratedStoreError("strategy_validation_reports_must_be_mapping")
        if not isinstance(pre_trade_council_envelopes, Mapping):
            raise IntegratedStoreError("pre_trade_council_envelopes_must_be_mapping")

        rows = tuple(opportunities)
        scan_report = self.scan_opportunities(
            rows, now_utc=now_utc,
            trigger_confirmations=trigger_confirmations,
            **scan_options,
        )
        return evaluate_research_pipeline(
            scan_report, rows,
            fusion_by_opportunity_id=fusion_by_opportunity_id,
            research_packets_by_opportunity_id=research_packets_by_opportunity_id,
            strategy_validation_reports=strategy_validation_reports,
            require_strategy_validation=True,
            pre_trade_council_envelopes=pre_trade_council_envelopes,
            require_pre_trade_council=True,
        )

    def persist_research_pipeline_report(
        self, report, *, actor_ref: str, recorded_at_utc: str,
        event_id: str, idempotency_key: str, ranking_event_id: str | None = None,
        technical_research_event_id: str | None = None,
    ):
        """Append one idempotent audit event for a non-executing research gate report.

        Caller attribution is not authenticated identity. READY_FOR_HUMAN_REVIEW
        entries must carry verified strategy and council reports; blocked entries
        may be recorded without them so fail-closed outcomes remain auditable.
        """
        from mgx.financial_intelligence_architecture import (
            ResearchDisposition, assert_no_execution_authority,
        )
        from mgx.research_pipeline import ResearchPipelineReport
        from mgx.strategy_validation import (
            StrategyValidationReport, ValidationDisposition,
            assert_no_execution_authority as assert_no_strategy_execution_authority,
            verify_strategy_validation_report,
        )
        from mgx.pre_trade_council import (
            PreTradeCouncilEnvelope, CouncilStatus,
            verify_pre_trade_council_envelope,
        )

        if not isinstance(report, ResearchPipelineReport):
            raise IntegratedStoreError("research_pipeline_report_required")
        if report.human_approval_required is not True or report.execution_allowed is not False:
            raise IntegratedStoreError("research_pipeline_report_execution_authority_invalid")
        if not isinstance(report.evaluations, tuple):
            raise IntegratedStoreError("research_pipeline_evaluations_must_be_tuple")

        evaluations = []
        for item in report.evaluations:
            assert_no_execution_authority(item.gate_result)
            strategy = item.strategy_validation
            council = item.pre_trade_council
            if strategy is not None:
                if not isinstance(strategy, StrategyValidationReport):
                    raise IntegratedStoreError("strategy_validation_report_type_invalid")
                assert_no_strategy_execution_authority(strategy)
                if not verify_strategy_validation_report(strategy):
                    raise IntegratedStoreError("strategy_validation_report_integrity_invalid")
            if council is not None:
                if not isinstance(council, PreTradeCouncilEnvelope):
                    raise IntegratedStoreError("pre_trade_council_envelope_type_invalid")
                if not verify_pre_trade_council_envelope(council):
                    raise IntegratedStoreError("pre_trade_council_envelope_integrity_invalid")

            if item.gate_result.disposition is ResearchDisposition.READY_FOR_HUMAN_REVIEW:
                if (strategy is not None
                        and strategy.disposition is not ValidationDisposition.PASS_FOR_HUMAN_REVIEW):
                    raise IntegratedStoreError("ready_research_strategy_validation_not_passed")
                if strategy is None or council is None:
                    raise IntegratedStoreError("ready_research_requires_strategy_and_council_reports")
                if (council.proposal.proposal_id != item.opportunity_id
                        or strategy.instrument_id != council.proposal.instrument_id
                        or strategy.as_of_utc != council.proposal.as_of_utc
                        or council.result.status is not CouncilStatus.READY_FOR_HUMAN_REVIEW):
                    raise IntegratedStoreError("ready_research_report_identity_mismatch")

            account = item.account_risk
            evaluations.append({
                "opportunity_id": item.opportunity_id,
                "scan_disposition": item.scan_disposition,
                "research_disposition": item.gate_result.disposition.value,
                "reasons": list(item.gate_result.reasons),
                "human_approval_required": item.gate_result.human_approval_required,
                "execution_allowed": item.gate_result.execution_allowed,
                "strategy_validation": ({
                    "report_hash": strategy.report_hash,
                    "strategy_id": strategy.strategy_id,
                    "instrument_id": strategy.instrument_id,
                    "as_of_utc": strategy.as_of_utc,
                    "disposition": strategy.disposition.value,
                    "dataset_manifest_hash": strategy.dataset_manifest_hash,
                    "dataset_ids": list(strategy.dataset_ids),
                    "source_ids": list(strategy.source_ids),
                    "evidence_ids": list(strategy.evidence_ids),
                } if strategy is not None else None),
                "pre_trade_council": ({
                    "report_hash": council.report_hash,
                    "proposal_id": council.proposal.proposal_id,
                    "instrument_id": council.proposal.instrument_id,
                    "side": council.proposal.side.value,
                    "timeframe": council.proposal.timeframe,
                    "as_of_utc": council.proposal.as_of_utc,
                    "dataset_hash": council.proposal.dataset_hash,
                    "source_ids": list(council.proposal.source_ids),
                    "evidence_ids": list(council.proposal.evidence_ids),
                    "status": council.result.status.value,
                } if council is not None else None),
                "account_risk": ({
                    "account_id": account.account_id,
                    "dataset_hash": account.dataset_hash,
                    "source_ids": list(account.source_ids),
                    "evidence_ids": list(account.evidence_ids),
                    "source_revisions": [list(row) for row in account.source_revisions],
                    "source_health_states": [list(row) for row in account.source_health_states],
                    "source_validation_reasons": list(account.source_validation_reasons),
                    "rules_source_ids": list(account.rules_source_ids),
                    "rules_source_revisions": [list(row) for row in account.rules_source_revisions],
                    "rules_source_health_states": [list(row) for row in account.rules_source_health_states],
                    "rules_source_validation_reasons": list(account.rules_source_validation_reasons),
                    "twin": asdict(account.twin) if account.twin is not None else None,
                    "guard": asdict(account.guard) if account.guard is not None else None,
                    "permission_decision": (
                        asdict(account.permission_decision)
                        if account.permission_decision is not None else None
                    ),
                    "maximum_permitted_position_size": account.maximum_permitted_position_size,
                } if account is not None else None),
            })

        has_ready_decision = any(
            item.gate_result.disposition is ResearchDisposition.READY_FOR_HUMAN_REVIEW
            for item in report.evaluations
        )
        if ranking_event_id is None and has_ready_decision:
            raise IntegratedStoreError("ready_research_requires_ranking_event_reference")
        ranking_reference = (
            self._resolve_research_ranking_reference(
                ranking_event_id, evaluations, finalized_at_utc=recorded_at_utc,
            )
            if ranking_event_id is not None else None
        )
        technical_reference = (
            self._resolve_technical_research_reference(technical_research_event_id, evaluations)
            if technical_research_event_id is not None else None
        )
        if technical_research_event_id is not None and len(evaluations) != 1:
            raise IntegratedStoreError("technical_research_reference_requires_single_evaluation")
        payload = {
            "schema_version": "MGX_RESEARCH_GATE_DECISION_V1",
            "evaluation_count": len(evaluations),
            "human_approval_required": True,
            "execution_allowed": False,
            "ranking_reference": ranking_reference,
            "technical_research_reference": technical_reference,
            "evaluations": evaluations,
        }
        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed")
        event = self.phase3.append(
            event_id=event_id, event_type="research_gate_decision",
            subject_id=event_id, actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc,
            idempotency_key=idempotency_key, payload=payload,
        )
        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed_after_append")
        return event

    def evaluate_account_research_pipeline(
        self, opportunities, *, now_utc: str, trigger_confirmations,
        fusion_by_opportunity_id, research_packets_by_opportunity_id,
        account_risk_contexts, strategy_validation_reports,
        pre_trade_council_envelopes, require_account_currency_risk: bool = False,
        **scan_options,
    ):
        """Run the full research path with mandatory Account Survival context.

        Every MIEDS human-review candidate must have a fresh, provenance-bound
        account snapshot and verified applicable rule contract. Account vetoes
        precede the financial research disposition. No pre-trade proposal or
        order is constructed and execution authority remains disabled.
        """
        from dataclasses import replace
        from collections.abc import Mapping
        from mgx.account_survival import AccountType, PropRuleSet
        from mgx.gfimac import GFIMACError, SourceStatus
        from mgx.research_pipeline import AccountRiskContext, evaluate_research_pipeline

        if not isinstance(account_risk_contexts, Mapping):
            raise IntegratedStoreError("account_risk_contexts_must_be_mapping")
        if not isinstance(require_account_currency_risk, bool):
            raise IntegratedStoreError("require_account_currency_risk_must_be_boolean")
        if "defer_account_risk_gate" in scan_options:
            raise IntegratedStoreError("account_risk_gate_deferral_is_store_managed")
        rows = tuple(opportunities)
        registry, health, revisions = self.gfimac_snapshot_details(as_of_utc=now_utc)
        verified_contexts = {}
        for opportunity_id, context in account_risk_contexts.items():
            if not isinstance(context, AccountRiskContext):
                verified_contexts[opportunity_id] = context
                continue
            try:
                context.validate()
                evaluation_time = self._parse_utc(
                    context.evaluation_time_utc, "account_evaluation_time_utc"
                )
                current_time = self._parse_utc(now_utc, "now_utc")
            except (TypeError, ValueError):
                verified_contexts[opportunity_id] = context
                continue

            # Re-evaluate freshness against the actual pipeline cutoff, never
            # against a caller-selected earlier or future timestamp.
            context = replace(
                context,
                evaluation_time_utc=current_time.isoformat().replace("+00:00", "Z"),
            )
            source_revisions = []
            source_health_states = []
            source_failures = []
            account_currency_source_failures = []
            if require_account_currency_risk:
                if context.account_currency_valuation is None or context.account_currency_risk_policy is None:
                    account_currency_source_failures.append("account_currency_valuation_or_policy_missing")
                elif context.profile.base_currency != context.account_currency_valuation.account_currency:
                    account_currency_source_failures.append("account_currency_does_not_match_account_profile")
                for fx_source_id in context.account_currency_source_ids:
                    try:
                        fx_source = registry.get(fx_source_id)
                    except GFIMACError:
                        account_currency_source_failures.append("account_currency_source_not_registered:" + fx_source_id)
                        continue
                    fx_state = health.get(fx_source_id, "SOURCE_HEALTH_MISSING")
                    fx_revision = revisions.get(fx_source_id)
                    if fx_revision is not None:
                        source_revisions.append((fx_source_id, fx_revision))
                    source_health_states.append((fx_source_id, fx_state))
                    if fx_source.status is not SourceStatus.REVIEWED:
                        account_currency_source_failures.append("account_currency_source_not_reviewed:" + fx_source_id)
                    if "fx_conversion_quotes" not in fx_source.data_categories:
                        account_currency_source_failures.append("fx_conversion_quote_category_missing:" + fx_source_id)
                    if context.profile.account_id not in fx_source.coverage:
                        account_currency_source_failures.append("account_currency_source_scope_mismatch:" + fx_source_id)
                    if fx_state != "RECENT_SUCCESS_REPORTED":
                        account_currency_source_failures.append("account_currency_source_health_not_recent_success:" + fx_source_id)
            for source_id in context.source_ids:
                try:
                    source = registry.get(source_id)
                except GFIMACError:
                    source_health_states.append((source_id, "SOURCE_NOT_REGISTERED"))
                    source_failures.append("account_source_not_registered:" + source_id)
                    continue
                revision = revisions.get(source_id)
                state = health.get(source_id, "SOURCE_HEALTH_MISSING")
                if revision is not None:
                    source_revisions.append((source_id, revision))
                source_health_states.append((source_id, state))
                if source.status is not SourceStatus.REVIEWED:
                    source_failures.append("account_source_not_reviewed:" + source_id)
                if "account_snapshot" not in source.data_categories:
                    source_failures.append("account_snapshot_category_missing:" + source_id)
                if context.profile.account_id not in source.coverage:
                    source_failures.append("account_source_scope_mismatch:" + source_id)
                if state != "RECENT_SUCCESS_REPORTED":
                    source_failures.append("account_source_health_not_recent_success:" + source_id)

            rules_source_revisions = []
            rules_source_health_states = []
            rules_source_failures = []
            if context.profile.account_type is AccountType.PROP:
                if not isinstance(context.rules, PropRuleSet):
                    rules_source_failures.append("prop_ruleset_missing_or_unverified")
                elif not context.rules_source_ids:
                    rules_source_failures.append("prop_rules_source_ids_missing")
                for rules_source_id in context.rules_source_ids:
                    try:
                        rules_source = registry.get(rules_source_id)
                    except GFIMACError:
                        rules_source_health_states.append((rules_source_id, "SOURCE_NOT_REGISTERED"))
                        rules_source_failures.append("prop_rules_source_not_registered:" + rules_source_id)
                        continue
                    rules_revision = revisions.get(rules_source_id)
                    rules_state = health.get(rules_source_id, "SOURCE_HEALTH_MISSING")
                    if rules_revision is not None:
                        rules_source_revisions.append((rules_source_id, rules_revision))
                    rules_source_health_states.append((rules_source_id, rules_state))
                    if rules_source.status is not SourceStatus.REVIEWED:
                        rules_source_failures.append("prop_rules_source_not_reviewed:" + rules_source_id)
                    if "prop_rules" not in rules_source.data_categories:
                        rules_source_failures.append("prop_rules_category_missing:" + rules_source_id)
                    if isinstance(context.rules, PropRuleSet):
                        covered = {value.casefold() for value in rules_source.coverage}
                        if context.rules.firm.casefold() not in covered:
                            rules_source_failures.append("prop_rules_firm_scope_mismatch:" + rules_source_id)
                        if rules_source.official_url != context.rules.official_source_url:
                            rules_source_failures.append("prop_rules_official_url_mismatch:" + rules_source_id)
                        if rules_source.reviewed_at_utc != context.rules.retrieved_at_utc:
                            rules_source_failures.append("prop_rules_review_timestamp_mismatch:" + rules_source_id)
                    if rules_state != "RECENT_SUCCESS_REPORTED":
                        rules_source_failures.append("prop_rules_source_health_not_recent_success:" + rules_source_id)

            verified_contexts[opportunity_id] = replace(
                context,
                source_revisions=tuple(source_revisions),
                source_health_states=tuple(source_health_states),
                source_validation_reasons=tuple(sorted(set(source_failures + account_currency_source_failures))),
                rules_source_revisions=tuple(rules_source_revisions),
                rules_source_health_states=tuple(rules_source_health_states),
                rules_source_validation_reasons=tuple(sorted(set(rules_source_failures))),
            )

        # Do not approve multiple simultaneous candidates against the same
        # caller-supplied remaining-risk budget. No persistent reservation or
        # batch portfolio allocator exists yet, so duplicate account allocation
        # is deliberately held for an explicit aggregate-risk stage.
        account_candidates = {}
        for candidate in rows:
            context = verified_contexts.get(candidate.opportunity_id)
            if isinstance(context, AccountRiskContext):
                account_key = context.profile.account_id.casefold()
                account_candidates.setdefault(account_key, []).append(candidate.opportunity_id)
        for candidate_ids in account_candidates.values():
            if len(candidate_ids) > 1:
                for candidate_id in candidate_ids:
                    context = verified_contexts[candidate_id]
                    reasons = tuple(sorted(set(
                        context.source_validation_reasons
                        + ("multiple_candidates_same_account_requires_aggregate_risk_gate",)
                    )))
                    verified_contexts[candidate_id] = replace(
                        context, source_validation_reasons=reasons,
                    )

        scan_report = self._scan_account_gate_opportunities(
            rows, now_utc=now_utc,
            trigger_confirmations=trigger_confirmations,
            **scan_options,
        )
        return evaluate_research_pipeline(
            scan_report, rows,
            fusion_by_opportunity_id=fusion_by_opportunity_id,
            research_packets_by_opportunity_id=research_packets_by_opportunity_id,
            account_risk_contexts=verified_contexts,
            require_account_context=True,
            require_trade_permission=True,
            require_rule_source_validation=True,
            require_account_currency_risk=require_account_currency_risk,
            strategy_validation_reports=strategy_validation_reports,
            require_strategy_validation=True,
            pre_trade_council_envelopes=pre_trade_council_envelopes,
            require_pre_trade_council=True,
        )

    def persist_account_research_report(
        self, report, *, actor_ref: str, recorded_at_utc: str,
        event_id: str, idempotency_key: str,
    ):
        """Append one immutable account-aware research decision report.

        This records caller-supplied attribution and evidence provenance; it
        does not authenticate actor_ref or independently verify account data.
        One report is one atomic Phase 3 journal event.
        """
        from mgx.financial_intelligence_architecture import (
            ResearchDisposition, assert_no_execution_authority,
        )
        from mgx.account_survival import PermissionStatus
        from mgx.research_pipeline import ResearchPipelineReport
        from mgx.strategy_validation import (
            StrategyValidationReport,
            assert_no_execution_authority as assert_no_strategy_execution_authority,
            verify_strategy_validation_report,
        )
        from mgx.pre_trade_council import (
            PreTradeCouncilEnvelope, verify_pre_trade_council_envelope,
        )

        if not isinstance(report, ResearchPipelineReport):
            raise IntegratedStoreError("account_research_report_required")
        if report.human_approval_required is not True or report.execution_allowed is not False:
            raise IntegratedStoreError("account_research_report_execution_authority_invalid")

        evaluations = []
        for item in report.evaluations:
            assert_no_execution_authority(item.gate_result)
            account = item.account_risk
            if account is None:
                raise IntegratedStoreError("account_risk_evaluation_required_for_persistence")
            if item.gate_result.disposition is ResearchDisposition.READY_FOR_HUMAN_REVIEW:
                source_ids = tuple(account.source_ids)
                evidence_ids = tuple(account.evidence_ids)
                source_health = tuple(account.source_health_states)
                source_revisions = tuple(account.source_revisions)
                health_ids = tuple(row[0] for row in source_health if isinstance(row, (tuple, list)) and len(row) == 2)
                revision_ids = tuple(row[0] for row in source_revisions if isinstance(row, (tuple, list)) and len(row) == 2)
                lineage_invalid = (
                    not source_ids or not evidence_ids
                    or len(source_ids) != len(set(source_ids))
                    or len(evidence_ids) != len(set(evidence_ids))
                    or set(health_ids) != set(source_ids) or len(health_ids) != len(source_health)
                    or set(revision_ids) != set(source_ids) or len(revision_ids) != len(source_revisions)
                    or any(not isinstance(value, str) or not value.strip() for value in source_ids + evidence_ids)
                    or any(not isinstance(row, (tuple, list)) or len(row) != 2
                           or row[1] != "RECENT_SUCCESS_REPORTED" for row in source_health)
                    or not isinstance(account.dataset_hash, str)
                    or not re.fullmatch(r"[0-9a-fA-F]{64}", account.dataset_hash)
                    or account.account_type not in {"REAL", "PROP"}
                    or not isinstance(account.evaluation_time_utc, str)
                    or not isinstance(account.max_snapshot_age_seconds, int)
                    or isinstance(account.max_snapshot_age_seconds, bool)
                    or account.max_snapshot_age_seconds < 0
                )
                if account.account_type == "PROP":
                    rules_ids = tuple(account.rules_source_ids)
                    rules_health = tuple(account.rules_source_health_states)
                    rules_revisions = tuple(account.rules_source_revisions)
                    rules_health_ids = tuple(row[0] for row in rules_health if isinstance(row, (tuple, list)) and len(row) == 2)
                    rules_revision_ids = tuple(row[0] for row in rules_revisions if isinstance(row, (tuple, list)) and len(row) == 2)
                    lineage_invalid = lineage_invalid or (
                        not rules_ids
                        or len(rules_ids) != len(set(rules_ids))
                        or set(rules_health_ids) != set(rules_ids) or len(rules_health_ids) != len(rules_health)
                        or set(rules_revision_ids) != set(rules_ids) or len(rules_revision_ids) != len(rules_revisions)
                        or any(not isinstance(row, (tuple, list)) or len(row) != 2
                               or row[1] != "RECENT_SUCCESS_REPORTED" for row in rules_health)
                    )
                elif account.rules_source_ids or account.rules_source_health_states or account.rules_source_revisions:
                    lineage_invalid = True
                try:
                    account_eval_time = self._parse_utc(
                        account.evaluation_time_utc, "account_evaluation_time_utc"
                    )
                    recorded_time = self._parse_utc(
                        recorded_at_utc, "account_recorded_at_utc"
                    )
                    snapshot_time = self._parse_utc(
                        account.twin.as_of_utc if account.twin is not None else "",
                        "account_snapshot_as_of_utc",
                    )
                    snapshot_age = (recorded_time - snapshot_time).total_seconds()
                except (TypeError, ValueError):
                    lineage_invalid = True
                    snapshot_age = -1
                    account_eval_time = None
                    recorded_time = None
                if (account_eval_time is None or recorded_time is None
                        or account_eval_time > recorded_time
                        or snapshot_age < 0
                        or snapshot_age > account.max_snapshot_age_seconds):
                    lineage_invalid = True
                if (lineage_invalid
                        or not isinstance(account.account_id, str)
                        or not account.account_id.strip()
                        or account.guard is None
                        or account.guard.compliance_status not in {"PASS", "PASS_VERIFIED_RULESET"}
                        or account.guard.blockers
                        or account.twin is None
                        or account.twin.account_id != account.account_id
                        or account.twin.account_survival_status != "HEALTHY"
                        or account.permission_decision is None
                        or account.permission_decision.order_id != item.opportunity_id
                        or account.maximum_permitted_position_size != account.twin.maximum_permitted_position_size
                        or account.permission_decision.status not in {
                            PermissionStatus.APPROVED, PermissionStatus.APPROVED_WITH_LIMITS,
                        }
                        or account.source_validation_reasons
                        or account.rules_source_validation_reasons
                        or any(state != "RECENT_SUCCESS_REPORTED"
                               for _, state in account.source_health_states)
                        or any(state != "RECENT_SUCCESS_REPORTED"
                               for _, state in account.rules_source_health_states)):
                    raise IntegratedStoreError("account_guard_ready_evaluation_not_verified")
            if not isinstance(item.strategy_validation, StrategyValidationReport):
                raise IntegratedStoreError("strategy_validation_report_required_for_persistence")
            assert_no_strategy_execution_authority(item.strategy_validation)
            if not verify_strategy_validation_report(item.strategy_validation):
                raise IntegratedStoreError("strategy_validation_report_integrity_invalid")
            if not isinstance(item.pre_trade_council, PreTradeCouncilEnvelope):
                raise IntegratedStoreError("pre_trade_council_envelope_required_for_persistence")
            if not verify_pre_trade_council_envelope(item.pre_trade_council):
                raise IntegratedStoreError("pre_trade_council_envelope_integrity_invalid")
            evaluations.append({
                "opportunity_id": item.opportunity_id,
                "scan_disposition": item.scan_disposition,
                "research_disposition": item.gate_result.disposition.value,
                "reasons": list(item.gate_result.reasons),
                "human_approval_required": item.gate_result.human_approval_required,
                "execution_allowed": item.gate_result.execution_allowed,
                "strategy_validation": asdict(item.strategy_validation),
                "pre_trade_council": asdict(item.pre_trade_council),
                "account_risk": {
                    "account_id": account.account_id,
                    "account_type": account.account_type,
                    "evaluation_time_utc": account.evaluation_time_utc,
                    "max_snapshot_age_seconds": account.max_snapshot_age_seconds,
                    "source_ids": list(account.source_ids),
                    "evidence_ids": list(account.evidence_ids),
                    "dataset_hash": account.dataset_hash,
                    "source_revisions": [list(row) for row in account.source_revisions],
                    "source_health_states": [list(row) for row in account.source_health_states],
                    "source_validation_reasons": list(account.source_validation_reasons),
                    "rules_source_ids": list(account.rules_source_ids),
                    "rules_source_revisions": [list(row) for row in account.rules_source_revisions],
                    "rules_source_health_states": [list(row) for row in account.rules_source_health_states],
                    "rules_source_validation_reasons": list(account.rules_source_validation_reasons),
                    "twin": asdict(account.twin) if account.twin is not None else None,
                    "guard": asdict(account.guard) if account.guard is not None else None,
                    "permission_decision": (
                        asdict(account.permission_decision)
                        if account.permission_decision is not None else None
                    ),
                    "maximum_permitted_position_size": account.maximum_permitted_position_size,
                },
            })

        payload = {
            "schema_version": "MGX_ACCOUNT_RESEARCH_GATE_V1",
            "evaluation_count": len(evaluations),
            "human_approval_required": True,
            "execution_allowed": False,
            "evaluations": evaluations,
        }
        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed")
        event = self.phase3.append(
            event_id=event_id, event_type="account_guard_decision",
            subject_id=event_id, actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc,
            idempotency_key=idempotency_key, payload=payload,
        )
        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed_after_append")
        return event


    def _validate_account_source_lineage_at(self, account, *, valid_at_utc):
        """Require the exact account/rules source revisions to remain healthy at finalization."""
        try:
            valid_time = self._parse_utc(valid_at_utc, "account_lineage_valid_at_utc")
            _, current_health, current_revisions = self.gfimac_snapshot_details(
                as_of_utc=valid_time.isoformat().replace("+00:00", "Z")
            )
        except (SourceHealthError, TypeError, ValueError) as exc:
            raise IntegratedStoreError("account_guard_source_snapshot_unavailable") from exc

        groups = (
            ("account", account.get("source_ids"), account.get("source_revisions"),
             account.get("source_health_states")),
            ("rules", account.get("rules_source_ids", []),
             account.get("rules_source_revisions", []),
             account.get("rules_source_health_states", [])),
        )
        for label, source_ids, revisions, health_states in groups:
            if not source_ids and label == "rules":
                if revisions or health_states:
                    raise IntegratedStoreError("account_guard_rules_source_lineage_invalid")
                continue
            if (not isinstance(source_ids, list) or not source_ids
                    or not isinstance(revisions, list)
                    or not isinstance(health_states, list)):
                raise IntegratedStoreError(f"account_guard_{label}_source_lineage_invalid")
            revision_map = {
                row[0]: row[1] for row in revisions
                if isinstance(row, list) and len(row) == 2
            }
            health_map = {
                row[0]: row[1] for row in health_states
                if isinstance(row, list) and len(row) == 2
            }
            if (len(revision_map) != len(revisions)
                    or len(health_map) != len(health_states)
                    or set(source_ids) != set(revision_map)
                    or set(source_ids) != set(health_map)):
                raise IntegratedStoreError(f"account_guard_{label}_source_lineage_invalid")
            for source_id in source_ids:
                if current_revisions.get(source_id) != revision_map[source_id]:
                    raise IntegratedStoreError(
                        f"account_guard_{label}_source_revision_changed"
                    )
                if (health_map[source_id] != "RECENT_SUCCESS_REPORTED"
                        or current_health.get(source_id) != "RECENT_SUCCESS_REPORTED"):
                    raise IntegratedStoreError(
                        f"account_guard_{label}_source_health_not_current"
                    )

    def _resolve_account_guard_reference(
        self, account_guard_event_id, opportunity_id, opportunity_manifest=None,
        expected_recorded_at_utc=None, valid_at_utc=None,
    ):
        """Resolve a prior persisted Account Survival pass for one exact opportunity."""
        from mgx.account_survival import PermissionStatus
        import re

        if not isinstance(account_guard_event_id, str) or not account_guard_event_id.strip():
            raise IntegratedStoreError("account_guard_event_id_required")
        if not isinstance(opportunity_id, str) or not opportunity_id.strip():
            raise IntegratedStoreError("account_guard_opportunity_id_required")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        try:
            event = self.phase3.get_event(account_guard_event_id)
        except Phase3StoreError as exc:
            raise IntegratedStoreError("account_guard_event_lookup_failed") from exc
        if event is None:
            raise IntegratedStoreError("account_guard_event_not_found")
        payload = event.payload
        if (event.event_type != "account_guard_decision"
                or event.event_id != account_guard_event_id
                or event.subject_id != account_guard_event_id
                or payload.get("schema_version") != "MGX_ACCOUNT_RESEARCH_GATE_V1"
                or payload.get("human_approval_required") is not True
                or payload.get("execution_allowed") is not False):
            raise IntegratedStoreError("account_guard_event_invalid")
        if expected_recorded_at_utc is not None:
            try:
                expected_time = self._parse_utc(expected_recorded_at_utc, "expected_account_guard_time")
                actual_time = self._parse_utc(event.recorded_at_utc, "account_guard_recorded_at_utc")
            except (TypeError, ValueError) as exc:
                raise IntegratedStoreError("account_guard_timestamp_invalid") from exc
            if actual_time != expected_time:
                raise IntegratedStoreError("account_guard_proof_not_fresh_for_ranking_cutoff")
        evaluations = payload.get("evaluations")
        if not isinstance(evaluations, list):
            raise IntegratedStoreError("account_guard_evaluations_invalid")
        matches = [
            row for row in evaluations
            if isinstance(row, dict) and row.get("opportunity_id") == opportunity_id
        ]
        if len(matches) != 1:
            raise IntegratedStoreError("account_guard_opportunity_reference_mismatch")
        row = matches[0]
        account = row.get("account_risk")
        guard = account.get("guard") if isinstance(account, dict) else None
        twin = account.get("twin") if isinstance(account, dict) else None
        permission = account.get("permission_decision") if isinstance(account, dict) else None
        try:
            account_eval_time = self._parse_utc(
                account.get("evaluation_time_utc") if isinstance(account, dict) else None,
                "account_guard_evaluation_time",
            )
            account_recorded_time = self._parse_utc(
                event.recorded_at_utc, "account_guard_recorded_at_utc",
            )
            snapshot_time = self._parse_utc(
                twin.get("as_of_utc") if isinstance(twin, dict) else None,
                "account_guard_snapshot_time",
            )
            account_snapshot_age = (account_recorded_time - snapshot_time).total_seconds()
        except (TypeError, ValueError) as exc:
            raise IntegratedStoreError("account_guard_timestamp_invalid") from exc
        if valid_at_utc is not None:
            try:
                valid_time = self._parse_utc(valid_at_utc, "account_guard_valid_at_utc")
                validity_age = (valid_time - snapshot_time).total_seconds()
            except (TypeError, ValueError) as exc:
                raise IntegratedStoreError("account_guard_timestamp_invalid") from exc
            if valid_time < account_recorded_time:
                raise IntegratedStoreError("account_guard_finalization_precedes_decision")
            if (validity_age < 0
                    or not isinstance(account, dict)
                    or isinstance(account.get("max_snapshot_age_seconds"), bool)
                    or not isinstance(account.get("max_snapshot_age_seconds"), int)
                    or validity_age > account.get("max_snapshot_age_seconds")):
                raise IntegratedStoreError("account_guard_proof_expired_before_finalization")
            if not isinstance(account, dict):
                raise IntegratedStoreError("account_guard_source_lineage_invalid")
            self._validate_account_source_lineage_at(
                account, valid_at_utc=valid_time.isoformat().replace("+00:00", "Z")
            )
        if (row.get("research_disposition") != "READY_FOR_HUMAN_REVIEW"
                or row.get("human_approval_required") is not True
                or row.get("execution_allowed") is not False
                or not isinstance(guard, dict)
                or guard.get("compliance_status") not in {"PASS", "PASS_VERIFIED_RULESET"}
                or guard.get("blockers") not in ([], ())
                or not isinstance(twin, dict)
                or twin.get("account_survival_status") != "HEALTHY"
                or not isinstance(account.get("account_id"), str)
                or not account.get("account_id")
                or twin.get("account_id") != account.get("account_id")
                or not isinstance(permission, dict)
                or permission.get("order_id") != opportunity_id
                or account.get("maximum_permitted_position_size") != twin.get("maximum_permitted_position_size")
                or permission.get("status") not in {
                    PermissionStatus.APPROVED.value,
                    PermissionStatus.APPROVED_WITH_LIMITS.value,
                }
                or account.get("source_validation_reasons")
                or account.get("rules_source_validation_reasons")
                or account.get("account_type") not in {"REAL", "PROP"}
                or not isinstance(account.get("source_ids"), list) or not account.get("source_ids")
                or not isinstance(account.get("evidence_ids"), list) or not account.get("evidence_ids")
                or len(account.get("source_ids", [])) != len(set(account.get("source_ids", [])))
                or len(account.get("evidence_ids", [])) != len(set(account.get("evidence_ids", [])))
                or not isinstance(account.get("dataset_hash"), str)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", account.get("dataset_hash", ""))
                or not isinstance(account.get("source_health_states"), list)
                or {row[0] for row in account.get("source_health_states", [])
                    if isinstance(row, list) and len(row) == 2} != set(account.get("source_ids", []))
                or len(account.get("source_health_states", [])) != len(account.get("source_ids", []))
                or not isinstance(account.get("source_revisions"), list)
                or {row[0] for row in account.get("source_revisions", [])
                    if isinstance(row, list) and len(row) == 2} != set(account.get("source_ids", []))
                or len(account.get("source_revisions", [])) != len(account.get("source_ids", []))
                or any(not isinstance(row, list) or len(row) != 2
                       or row[1] != "RECENT_SUCCESS_REPORTED"
                       for row in account.get("source_health_states", []))
                or (account.get("account_type") == "PROP" and (
                    not isinstance(account.get("rules_source_ids"), list)
                    or not account.get("rules_source_ids")
                    or {row[0] for row in account.get("rules_source_health_states", [])
                        if isinstance(row, list) and len(row) == 2} != set(account.get("rules_source_ids", []))
                    or {row[0] for row in account.get("rules_source_revisions", [])
                        if isinstance(row, list) and len(row) == 2} != set(account.get("rules_source_ids", []))
                    or len(account.get("rules_source_health_states", [])) != len(account.get("rules_source_ids", []))
                    or len(account.get("rules_source_revisions", [])) != len(account.get("rules_source_ids", []))
                    or any(not isinstance(row, list) or len(row) != 2
                           or row[1] != "RECENT_SUCCESS_REPORTED"
                           for row in account.get("rules_source_health_states", []))
                ))
                or (account.get("account_type") == "REAL" and (
                    account.get("rules_source_ids") or account.get("rules_source_health_states")
                    or account.get("rules_source_revisions")
                ))
                or account_eval_time > account_recorded_time
                or isinstance(account.get("max_snapshot_age_seconds"), bool)
                or not isinstance(account.get("max_snapshot_age_seconds"), int)
                or account.get("max_snapshot_age_seconds") < 0
                or account_snapshot_age < 0
                or account_snapshot_age > account.get("max_snapshot_age_seconds")):
            raise IntegratedStoreError("account_guard_pass_not_verified_for_opportunity")
        if opportunity_manifest is not None:
            strategy = row.get("strategy_validation")
            council = row.get("pre_trade_council")
            proposal = council.get("proposal") if isinstance(council, dict) else None
            if (not isinstance(strategy, dict)
                    or not isinstance(proposal, dict)
                    or strategy.get("disposition") != "PASS_FOR_HUMAN_REVIEW"
                    or strategy.get("strategy_id") != opportunity_manifest.get("strategy_id")
                    or strategy.get("instrument_id") != opportunity_manifest.get("instrument_id")
                    or strategy.get("as_of_utc") != opportunity_manifest.get("as_of_utc")
                    or proposal.get("proposal_id") != opportunity_id
                    or proposal.get("instrument_id") != opportunity_manifest.get("instrument_id")
                    or proposal.get("side") != opportunity_manifest.get("direction")
                    or proposal.get("timeframe") != opportunity_manifest.get("entry_timeframe")
                    or proposal.get("as_of_utc") != opportunity_manifest.get("as_of_utc")
                    or council.get("result", {}).get("status") != "READY_FOR_HUMAN_REVIEW"):
                raise IntegratedStoreError("account_guard_opportunity_identity_mismatch")
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "sequence": event.sequence,
            "event_hash": event.event_hash,
        }


    def rank_and_persist_research_opportunities(
        self, opportunities, *, contexts_by_opportunity, dq_evidence_by_opportunity, now_utc: str,
        trigger_confirmations, actor_ref: str, event_id: str,
        idempotency_key: str, account_guard_event_id: str | None = None,
        **rank_options,
    ) -> PersistedResearchRankingResult:
        """Rank from store-owned source health and append one replayable audit event.

        Source contracts, revisions and health are read from one verified
        point-in-time registry snapshot. Caller-supplied health overrides are
        forbidden. The journal stores the exact opportunity/context manifest
        and ranking output in one idempotent analysis_run event. Attribution is
        not authenticated identity and the result never grants execution.
        """
        from mgx.gfimac import GFIMACError, SourceStatus
        from mgx.mieds import Evidence, Opportunity, OpportunityScanItem, OpportunityScanReport
        from mgx.dq_decision_gate import (
            DQEvidenceContext, evaluate_opportunity_dq_evidence,
        )
        from mgx.research_opportunity_ranker import (
            ResearchRankingContext, rank_research_opportunities,
        )

        forbidden = {"source_health_state_by_id", "require_source_health", "surveillance_state_by_opportunity"}
        if forbidden.intersection(rank_options):
            raise IntegratedStoreError("research_ranking_source_health_and_surveillance_are_store_managed")
        rows = tuple(opportunities)
        if any(not isinstance(item, Opportunity) for item in rows):
            raise IntegratedStoreError("research_ranking_opportunities_must_be_typed")
        if not isinstance(contexts_by_opportunity, dict):
            from collections.abc import Mapping
            if not isinstance(contexts_by_opportunity, Mapping):
                raise IntegratedStoreError("research_ranking_contexts_must_be_mapping")
        opportunity_ids = [item.opportunity_id for item in rows]
        if len(set(opportunity_ids)) != len(opportunity_ids):
            raise IntegratedStoreError("research_ranking_opportunity_ids_must_be_unique")
        extra_contexts = set(contexts_by_opportunity).difference(opportunity_ids)
        if extra_contexts:
            raise IntegratedStoreError("research_ranking_context_manifest_mismatch")
        from collections.abc import Mapping
        if not isinstance(dq_evidence_by_opportunity, Mapping):
            raise IntegratedStoreError("dq_evidence_contexts_must_be_mapping")
        missing_dq = set(opportunity_ids).difference(dq_evidence_by_opportunity)
        extra_dq = set(dq_evidence_by_opportunity).difference(opportunity_ids)
        if missing_dq or extra_dq:
            raise IntegratedStoreError("dq_evidence_context_manifest_mismatch")
        if not isinstance(trigger_confirmations, Mapping):
            raise IntegratedStoreError("research_ranking_trigger_confirmations_must_be_mapping")
        for opportunity_id, context in contexts_by_opportunity.items():
            if not isinstance(context, ResearchRankingContext):
                raise IntegratedStoreError(
                    "research_ranking_context_invalid:" + str(opportunity_id)
                )

        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed")
        registry, health, revisions = self.gfimac_snapshot_details(as_of_utc=now_utc)

        used_source_ids = set()
        for opportunity in rows:
            for evidence in (
                tuple(opportunity.supporting_evidence)
                + tuple(opportunity.contradictory_evidence)
            ):
                if not isinstance(evidence, Evidence):
                    raise IntegratedStoreError("research_ranking_evidence_must_be_typed")
                used_source_ids.update(evidence.source_ids)

        # A registered source must be reviewed and cover the exact instrument.
        # This is still registry metadata and caller-reported health, not a live
        # network probe or proof that a broker/provider is currently connected.
        source_health = dict(health)
        for source_id in sorted(used_source_ids):
            try:
                source = registry.get(source_id)
            except GFIMACError:
                source_health[source_id] = "SOURCE_NOT_REGISTERED"
                continue
            if source.status is not SourceStatus.REVIEWED:
                source_health[source_id] = "SOURCE_NOT_REVIEWED"
                continue
            scoped_instruments = {
                opportunity.instrument_id
                for opportunity in rows
                if any(
                    source_id in evidence.source_ids
                    for evidence in (
                        tuple(opportunity.supporting_evidence)
                        + tuple(opportunity.contradictory_evidence)
                    )
                )
            }
            if not scoped_instruments.issubset(set(source.coverage)):
                source_health[source_id] = "SOURCE_SCOPE_MISMATCH"

        dq_eligible = []
        dq_waiting = []
        dq_no_trade = []
        dq_statuses = {}
        dq_evidence_inputs = {}
        material_conflicts = set(rank_options.get("material_conflicts", ()))
        for opportunity in rows:
            oid = opportunity.opportunity_id
            context = dq_evidence_by_opportunity[oid]
            if not isinstance(context, DQEvidenceContext):
                raise IntegratedStoreError("dq_evidence_context_invalid:" + str(oid))
            dq_evidence_inputs[oid] = {
                "coverage_manifest": asdict(context.coverage_manifest),
                "calendar_snapshot": asdict(context.calendar_snapshot),
                "calendar_import": asdict(context.calendar),
                "instrument_registry_snapshot": [
                    asdict(item) for item in context.instrument_registry.snapshot()
                ],
                "instrument_registry_snapshot_hash": context.instrument_registry.snapshot_hash,
                "currency_registry_version": context.currency_registry.version,
                "currency_registry_entries": [
                    asdict(item) for item in sorted(
                        context.currency_registry._entries.values(),
                        key=lambda item: item.code,
                    )
                ],
                "venue_id": context.venue_id,
                "market_scope": context.market_scope,
                "exact_broker_symbol": context.exact_broker_symbol,
            }
            try:
                gate = evaluate_opportunity_dq_evidence(
                    opportunity, context, as_of_utc=now_utc,
                    trigger_confirmed=trigger_confirmations.get(oid, False),
                    material_conflict=oid in material_conflicts,
                )
            except (ValueError, TypeError) as exc:
                dq_statuses[oid] = {
                    "dq03": "COVERAGE_UNKNOWN",
                    "dq04": "CALENDAR_COMPLETENESS_UNKNOWN",
                    "dq06": "INSTRUMENT_MAPPING_UNKNOWN",
                    "reason": "dq_evidence_invalid:" + str(exc),
                }
                dq_waiting.append(OpportunityScanItem(
                    oid, "WAIT", dq_statuses[oid]["reason"], opportunity.score.score,
                ))
                continue
            dq_statuses[oid] = {
                "dq03": gate.dq03_status,
                "dq04": gate.dq04_status,
                "dq06": gate.dq06_status,
                "reasons": list(gate.reasons),
                "coverage_manifest_id": context.coverage_manifest.manifest_id,
                "calendar_snapshot_id": context.calendar_snapshot.snapshot_id,
                "calendar_raw_sha256": context.calendar_snapshot.raw_sha256,
                "venue_id": context.venue_id,
                "market_scope": context.market_scope,
                "exact_broker_symbol": context.exact_broker_symbol,
                "currency_registry_version": context.currency_registry.version,
            }
            if gate.dq03_status == "NOT_COVERED":
                dq_no_trade.append(OpportunityScanItem(
                    oid, "NO_TRADE", ";".join(gate.reasons) or "market_coverage_closed",
                    opportunity.score.score,
                ))
            elif (
                gate.dq03_status == "COVERED"
                and gate.dq04_status == "MANUALLY_MATCHED_TO_PUBLISHER"
                and gate.dq06_status == "INSTRUMENT_MAPPING_REVIEWED"
            ):
                dq_eligible.append(opportunity)
            else:
                dq_waiting.append(OpportunityScanItem(
                    oid, "WAIT", ";".join(gate.reasons) or "dq_evidence_not_accepted",
                    opportunity.score.score,
                ))

        eligible_ids = {item.opportunity_id for item in dq_eligible}
        report = rank_research_opportunities(
            dq_eligible,
            contexts_by_opportunity={
                key: value for key, value in contexts_by_opportunity.items()
                if key in eligible_ids
            },
            now_utc=now_utc,
            trigger_confirmations={
                key: value for key, value in trigger_confirmations.items()
                if key in eligible_ids
            },
            source_health_state_by_id=source_health,
            surveillance_state_by_opportunity={},
            **rank_options,
        )
        combined_scan = OpportunityScanReport(
            best_opportunities=report.scan.best_opportunities,
            high_quality_setups=report.scan.high_quality_setups,
            developing_setups=report.scan.developing_setups,
            waiting_for_confirmation=tuple(sorted(
                report.scan.waiting_for_confirmation + tuple(dq_waiting),
                key=lambda item: item.opportunity_id,
            )),
            rejected_opportunities=report.scan.rejected_opportunities,
            no_trade_candidates=tuple(sorted(
                report.scan.no_trade_candidates + tuple(dq_no_trade),
                key=lambda item: item.opportunity_id,
            )),
        )
        report = replace(
            report,
            scan=combined_scan,
            received_count=len(rows),
            pre_gate_wait_count=report.pre_gate_wait_count + len(dq_waiting),
        )
        if report.human_review_required is not True or report.execution_allowed is not False:
            raise IntegratedStoreError("research_ranking_execution_authority_invalid")

        account_guard_references = {}
        if account_guard_event_id is not None:
            for opportunity in rows:
                account_guard_references[opportunity.opportunity_id] = (
                    self._resolve_account_guard_reference(
                        account_guard_event_id, opportunity.opportunity_id,
                        asdict(opportunity), expected_recorded_at_utc=now_utc,
                        valid_at_utc=now_utc,
                    )
                )
        source_revisions = tuple(
            (source_id, revisions[source_id])
            for source_id in sorted(used_source_ids)
            if source_id in revisions
        )
        source_health_states = tuple(
            (source_id, source_health.get(source_id, "SOURCE_HEALTH_MISSING"))
            for source_id in sorted(used_source_ids)
        )
        payload = {
            "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
            "run_id": event_id,
            "as_of_utc": report.as_of_utc,
            "opportunity_count": len(rows),
            "context_count": len(contexts_by_opportunity),
            "source_revisions": [list(row) for row in source_revisions],
            "source_health_states": [list(row) for row in source_health_states],
            "dq_evidence_status_by_opportunity": dq_statuses,
            "dq_evidence_inputs_by_opportunity": dq_evidence_inputs,
            "account_guard_references": account_guard_references,
            "evidence_ids": sorted({
                evidence.evidence_id
                for opportunity in rows
                for evidence in (
                    tuple(opportunity.supporting_evidence)
                    + tuple(opportunity.contradictory_evidence)
                )
            }),
            "opportunities": [
                asdict(opportunity) for opportunity in rows
            ],
            "contexts_by_opportunity": {
                opportunity_id: asdict(context)
                for opportunity_id, context in sorted(contexts_by_opportunity.items())
            },
            "report": asdict(report),
            "human_review_required": True,
            "execution_allowed": False,
            "actor_ref_is_authenticated": False,
        }
        try:
            json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise IntegratedStoreError(
                "research_ranking_payload_not_finite_json"
            ) from exc

        event = self.phase3.append(
            event_id=event_id,
            event_type="analysis_run",
            subject_id=event_id,
            actor_ref=actor_ref,
            recorded_at_utc=now_utc,
            idempotency_key=idempotency_key,
            payload=payload,
        )
        if not self.verify():
            raise IntegratedStoreError(
                "integrated_journal_integrity_failed_after_research_ranking"
            )
        return PersistedResearchRankingResult(
            report=report,
            event=event,
            source_revisions=source_revisions,
            source_health_states=source_health_states,
        )

    def validate_provider_batch(self, batch, *, request):
        """Validate a normalized batch against the exact registered source revision."""
        from mgx.provider_adapter import (
            ProviderAdapterError, ProviderBatch, validate_provider_batch,
        )
        if not isinstance(batch, ProviderBatch):
            raise ProviderAdapterError("provider_batch_type_required")
        if not isinstance(batch.source_id, str) or not batch.source_id.strip():
            raise ProviderAdapterError("batch_source_id_required")
        revision, source = self.sources.get(batch.source_id)
        return validate_provider_batch(
            batch, request=request, source=source,
            expected_source_revision=revision,
        )

    @staticmethod
    def _parse_utc(value: str, field: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise IntegratedStoreError(f"{field}_required")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise IntegratedStoreError(f"{field}_invalid") from exc
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
            raise IntegratedStoreError(f"{field}_must_be_utc")
        return parsed.astimezone(timezone.utc)

    def ingest_provider_batch(
        self, batch, *, request, actor_ref: str, recorded_at_utc: str,
    ) -> ProviderIngestResult:
        """Validate and append a complete provider batch to the canonical journal.

        This stores caller-supplied normalized data only. It does not fetch a
        provider, create a health observation, or mark the source connected.
        """
        from mgx.provider_adapter import ProviderAdapterError
        validation = self.validate_provider_batch(batch, request=request)
        if not validation.promotion_eligible:
            return ProviderIngestResult(validation, False, None)
        recorded = self._parse_utc(recorded_at_utc, "recorded_at_utc")
        received = self._parse_utc(batch.received_at_utc, "batch_received_at_utc")
        if recorded < received:
            raise IntegratedStoreError("journal_record_time_before_provider_batch_receive")
        records = []
        for record in batch.records:
            processed = self._parse_utc(record.processing_time_utc, "record_processing_time_utc")
            if recorded < processed:
                raise IntegratedStoreError("journal_record_time_before_record_processing")
            item = asdict(record)
            item["quality_status"] = record.quality_status.value
            records.append(item)
        payload = {
            "schema_version": "MGX_PROVIDER_BATCH_V1",
            "request": asdict(request),
            "source_id": batch.source_id,
            "source_revision": batch.source_revision,
            "adapter_id": batch.adapter_id,
            "adapter_version": batch.adapter_version,
            "source_version": batch.source_version,
            "rights_basis": batch.rights_basis,
            "received_at_utc": batch.received_at_utc,
            "complete": batch.complete,
            "records": records,
            "validation": {
                "disposition": validation.disposition,
                "accepted_record_ids": list(validation.accepted_record_ids),
                "promotion_eligible": validation.promotion_eligible,
            },
        }
        request_identity = {
            "payload": payload, "actor_ref": actor_ref,
            "recorded_at_utc": recorded.isoformat().replace("+00:00", "Z"),
        }
        try:
            digest = hashlib.sha256(
                json.dumps(request_identity, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False).encode("utf-8")
            ).hexdigest()
        except (TypeError, ValueError) as exc:
            raise ProviderAdapterError("provider_batch_payload_not_canonical_json") from exc
        event = self.phase3.append(
            event_id=f"provider-batch:{digest[:48]}",
            event_type="market_data_batch",
            subject_id=request.request_id,
            actor_ref=actor_ref,
            recorded_at_utc=recorded.isoformat().replace("+00:00", "Z"),
            idempotency_key=f"provider-batch:{digest}",
            payload=payload,
        )
        return ProviderIngestResult(validation, True, event)

    def list_provider_batches_page(
        self, *, after_sequence: int = 0, limit: int = 100,
    ):
        """Return one journal page plus a cursor that includes non-market events.

        Pagination is over the canonical journal sequence, not only filtered
        market-data events. This prevents a consumer from becoming stuck when
        a page contains only other MGX event types.
        """
        if (isinstance(after_sequence, bool) or not isinstance(after_sequence, int)
                or after_sequence < 0):
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 999:
            raise IntegratedStoreError("limit_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        # Fetch one look-ahead event so has_more is exact, not a guess based
        # on a page that happens to be full.
        lookahead = self.phase3.list_events(
            after_sequence=after_sequence, limit=limit + 1,
        )
        has_more = len(lookahead) > limit
        journal_page = lookahead[:limit]
        next_after_sequence = (
            journal_page[-1].sequence if journal_page else after_sequence
        )
        batches = tuple(
            event for event in journal_page
            if event.event_type == "market_data_batch"
        )
        return batches, next_after_sequence, has_more

    def list_provider_batches(self, *, after_sequence: int = 0, limit: int = 100):
        """Backward-compatible filtered view of a single journal page."""
        batches, _, _ = self.list_provider_batches_page(
            after_sequence=after_sequence, limit=limit,
        )
        return batches

    def _resolve_technical_research_reference(self, technical_event_id, evaluation_rows):
        """Validate the exact persisted technical assembly linked to one gate decision."""
        import re

        if not isinstance(technical_event_id, str) or not technical_event_id.strip():
            raise IntegratedStoreError("technical_research_event_id_required")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        try:
            event = self.phase3.get_event(technical_event_id)
        except Phase3StoreError as exc:
            raise IntegratedStoreError("technical_research_event_lookup_failed") from exc
        if event is None:
            raise IntegratedStoreError("technical_research_event_not_found")
        payload = event.payload
        opportunity_id = payload.get("opportunity_id")
        hypothesis = payload.get("hypothesis")
        snapshot_ids = payload.get("snapshot_record_ids")
        supporting_ids = payload.get("supporting_record_ids")
        counter_ids = payload.get("counter_evidence_record_ids")
        evidence_hash = payload.get("gfimac_evidence_hash")
        if (event.event_type != "analysis_run"
                or event.event_id != technical_event_id
                or event.subject_id != opportunity_id
                or payload.get("schema_version") != "mgx.technical_research_assembly.v1"
                or payload.get("human_review_required") is not True
                or payload.get("execution_allowed") is not False
                or not isinstance(opportunity_id, str) or not opportunity_id.strip()
                or not isinstance(hypothesis, dict)
                or hypothesis.get("hypothesis_id") != opportunity_id
                or not isinstance(hypothesis.get("instrument_id"), str)
                or not hypothesis.get("instrument_id").strip()
                or not isinstance(snapshot_ids, list) or not snapshot_ids
                or any(not isinstance(value, str) or not value.strip() for value in snapshot_ids)
                or len(snapshot_ids) != len(set(snapshot_ids))
                or not isinstance(supporting_ids, list) or not supporting_ids
                or any(not isinstance(value, str) or not value.strip() for value in supporting_ids)
                or len(supporting_ids) != len(set(supporting_ids))
                or not isinstance(counter_ids, list)
                or any(not isinstance(value, str) or not value.strip() for value in counter_ids)
                or len(counter_ids) != len(set(counter_ids))
                or set(supporting_ids).intersection(counter_ids)
                or set(supporting_ids).union(counter_ids).difference(snapshot_ids)
                or not isinstance(evidence_hash, str)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", evidence_hash)):
            raise IntegratedStoreError("technical_research_event_invalid")
        if not isinstance(evaluation_rows, list) or len(evaluation_rows) != 1:
            raise IntegratedStoreError("technical_research_reference_requires_single_evaluation")
        row = evaluation_rows[0]
        if not isinstance(row, dict) or row.get("opportunity_id") != opportunity_id:
            raise IntegratedStoreError("technical_research_opportunity_reference_mismatch")
        account = row.get("account_risk")
        if not isinstance(account, dict):
            raise IntegratedStoreError("technical_research_account_risk_reference_missing")
        council = row.get("pre_trade_council")
        if council is not None and (
            council.get("proposal_id") != opportunity_id
            or council.get("instrument_id") != hypothesis.get("instrument_id")
            or council.get("side") != hypothesis.get("direction")
            or council.get("timeframe") != hypothesis.get("timeframe")
            or council.get("as_of_utc") != payload.get("recorded_snapshot_as_of_utc")
            or council.get("dataset_hash") != evidence_hash
        ):
            raise IntegratedStoreError("technical_research_council_reference_mismatch")
        strategy = row.get("strategy_validation")
        if strategy is not None and (
            strategy.get("instrument_id") != hypothesis.get("instrument_id")
            or strategy.get("as_of_utc") != payload.get("recorded_snapshot_as_of_utc")
        ):
            raise IntegratedStoreError("technical_research_strategy_reference_mismatch")
        if row.get("research_disposition") == "READY_FOR_HUMAN_REVIEW":
            if (account.get("guard") is None
                    or account["guard"].get("compliance_status") not in {"PASS", "PASS_VERIFIED_RULESET"}
                    or account["guard"].get("blockers")
                    or account.get("permission_decision") is None
                    or account["permission_decision"].get("status") not in {"APPROVED", "APPROVED_WITH_LIMITS"}):
                raise IntegratedStoreError("technical_research_ready_without_account_survival_pass")
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "sequence": event.sequence,
            "event_hash": event.event_hash,
            "opportunity_id": opportunity_id,
            "hypothesis_id": hypothesis["hypothesis_id"],
            "instrument_id": hypothesis["instrument_id"],
            "snapshot_as_of_utc": payload.get("recorded_snapshot_as_of_utc"),
            "snapshot_record_ids": snapshot_ids,
            "gfimac_evidence_hash": evidence_hash,
        }

    def _resolve_research_ranking_reference(
        self, ranking_event_id, evaluation_rows, *, finalized_at_utc=None,
    ):
        """Validate an immutable analysis_run reference and exact opportunity identity."""
        if not isinstance(ranking_event_id, str) or not ranking_event_id.strip():
            raise IntegratedStoreError("research_ranking_event_id_required")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        try:
            event = self.phase3.get_event(ranking_event_id)
        except Phase3StoreError as exc:
            raise IntegratedStoreError("research_ranking_event_lookup_failed") from exc
        if event is None:
            raise IntegratedStoreError("research_ranking_event_not_found")
        payload = event.payload
        if (event.event_type != "analysis_run"
                or event.event_id != ranking_event_id
                or event.subject_id != ranking_event_id
                or payload.get("schema_version") != "MGX_RESEARCH_OPPORTUNITY_RANKING_V1"
                or payload.get("run_id") != ranking_event_id
                or payload.get("human_review_required") is not True
                or payload.get("execution_allowed") is not False):
            raise IntegratedStoreError("research_ranking_event_invalid")
        opportunities = payload.get("opportunities")
        if not isinstance(opportunities, list):
            raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
        by_id = {}
        for opportunity in opportunities:
            if not isinstance(opportunity, dict):
                raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
            opportunity_id = opportunity.get("opportunity_id")
            if not isinstance(opportunity_id, str) or not opportunity_id.strip():
                raise IntegratedStoreError("research_ranking_opportunity_manifest_invalid")
            if opportunity_id in by_id:
                raise IntegratedStoreError("research_ranking_opportunity_manifest_duplicate")
            by_id[opportunity_id] = opportunity
        for row in evaluation_rows:
            if not isinstance(row, dict):
                raise IntegratedStoreError("research_gate_evaluation_invalid")
            opportunity = by_id.get(row.get("opportunity_id"))
            if opportunity is None:
                raise IntegratedStoreError("research_ranking_opportunity_reference_mismatch")
            if row.get("research_disposition") == "READY_FOR_HUMAN_REVIEW":
                ranking_report = payload.get("report")
                scan_report = ranking_report.get("scan") if isinstance(ranking_report, dict) else None
                best_opportunities = (
                    scan_report.get("best_opportunities")
                    if isinstance(scan_report, dict) else None
                )
                if not isinstance(best_opportunities, list):
                    raise IntegratedStoreError("research_ranking_result_manifest_invalid")
                ranked_candidates = [
                    candidate for candidate in best_opportunities
                    if isinstance(candidate, dict)
                    and candidate.get("opportunity_id") == row.get("opportunity_id")
                    and candidate.get("disposition") == "CANDIDATE_FOR_HUMAN_REVIEW"
                ]
                if len(ranked_candidates) != 1:
                    raise IntegratedStoreError(
                        "ready_research_opportunity_not_ranked_for_human_review"
                    )
                guard_refs = payload.get("account_guard_references")
                guard_ref = (
                    guard_refs.get(row.get("opportunity_id"))
                    if isinstance(guard_refs, dict) else None
                )
                if not isinstance(guard_ref, dict):
                    raise IntegratedStoreError(
                        "ready_research_account_guard_reference_required"
                    )
                expected_guard_ref = self._resolve_account_guard_reference(
                    guard_ref.get("event_id"), row.get("opportunity_id"), opportunity,
                    expected_recorded_at_utc=payload.get("as_of_utc"),
                    valid_at_utc=finalized_at_utc or payload.get("as_of_utc"),
                )
                if guard_ref != expected_guard_ref:
                    raise IntegratedStoreError(
                        "ready_research_account_guard_reference_integrity_mismatch"
                    )
                guard_event = self.phase3.get_event(guard_ref.get("event_id"))
                guard_rows = (
                    [item for item in guard_event.payload.get("evaluations", [])
                     if isinstance(item, dict)
                     and item.get("opportunity_id") == row.get("opportunity_id")]
                    if guard_event is not None else []
                )
                guard_account = (
                    guard_rows[0].get("account_risk")
                    if len(guard_rows) == 1 else None
                )
                final_account = row.get("account_risk")
                if (not isinstance(guard_account, dict)
                        or not isinstance(final_account, dict)
                        or not isinstance(guard_account.get("account_id"), str)
                        or not guard_account.get("account_id")
                        or guard_account.get("account_id") != final_account.get("account_id")):
                    raise IntegratedStoreError(
                        "research_account_guard_identity_mismatch"
                    )
                if expected_guard_ref["sequence"] >= event.sequence:
                    raise IntegratedStoreError(
                        "research_account_guard_reference_not_prior_to_ranking"
                    )
            strategy = row.get("strategy_validation")
            if strategy is not None:
                if (not isinstance(strategy, dict)
                        or strategy.get("strategy_id") != opportunity.get("strategy_id")
                        or strategy.get("instrument_id") != opportunity.get("instrument_id")
                        or strategy.get("as_of_utc") != opportunity.get("as_of_utc")):
                    raise IntegratedStoreError("research_ranking_strategy_reference_mismatch")
            council = row.get("pre_trade_council")
            if council is not None:
                if (not isinstance(council, dict)
                        or council.get("proposal_id") != opportunity.get("opportunity_id")
                        or council.get("instrument_id") != opportunity.get("instrument_id")
                        or council.get("as_of_utc") != opportunity.get("as_of_utc")):
                    raise IntegratedStoreError("research_ranking_council_reference_mismatch")
        return {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "sequence": event.sequence,
            "event_hash": event.event_hash,
        }

    def list_research_gate_decisions_page(
        self, *, after_sequence: int = 0, limit: int = 100,
    ):
        """Return persisted research-gate decisions with canonical journal cursors."""
        if (isinstance(after_sequence, bool) or not isinstance(after_sequence, int)
                or after_sequence < 0):
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 999:
            raise IntegratedStoreError("limit_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        lookahead = self.phase3.list_events(
            after_sequence=after_sequence, limit=limit + 1,
        )
        has_more = len(lookahead) > limit
        journal_page = lookahead[:limit]
        next_after_sequence = (
            journal_page[-1].sequence if journal_page else after_sequence
        )
        decisions = tuple(
            event for event in journal_page
            if event.event_type == "research_gate_decision"
        )
        for decision in decisions:
            ranking_reference = decision.payload.get("ranking_reference")
            if ranking_reference is not None:
                if not isinstance(ranking_reference, dict):
                    raise IntegratedStoreError("research_ranking_reference_invalid")
                expected = self._resolve_research_ranking_reference(
                    ranking_reference.get("event_id"),
                    decision.payload.get("evaluations", []),
                    finalized_at_utc=decision.recorded_at_utc,
                )
                if expected["sequence"] >= decision.sequence:
                    raise IntegratedStoreError("research_ranking_reference_not_prior_to_decision")
                if ranking_reference != expected:
                    raise IntegratedStoreError("research_ranking_reference_integrity_mismatch")
        return decisions, next_after_sequence, has_more

    def load_provider_records(
        self, *, as_of_utc: str, after_sequence: int = 0, page_size: int = 500,
    ):
        """Replay only batches and source revisions known at the requested instant."""
        from mgx.gfimac import DataRecord, DataStatus
        cutoff = self._parse_utc(as_of_utc, "as_of_utc")
        if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
            raise IntegratedStoreError("after_sequence_must_be_nonnegative_integer")
        if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 1000:
            raise IntegratedStoreError("page_size_out_of_range")
        if not self.phase3.verify():
            raise IntegratedStoreError("phase3_journal_integrity_failed")
        _, _, source_revisions = self.gfimac_snapshot_details(
            as_of_utc=cutoff.isoformat().replace("+00:00", "Z")
        )
        records = []
        cursor = after_sequence
        while True:
            page = self.phase3.list_events(after_sequence=cursor, limit=page_size)
            if not page:
                break
            for event in page:
                cursor = event.sequence
                if event.event_type != "market_data_batch":
                    continue
                event_time = self._parse_utc(event.recorded_at_utc, "event_recorded_at_utc")
                if event_time > cutoff:
                    continue
                payload = event.payload
                source_id = payload.get("source_id")
                if not isinstance(source_id, str) or not source_id:
                    raise IntegratedStoreError("persisted_provider_source_id_invalid")
                if source_id not in source_revisions:
                    raise IntegratedStoreError("provider_source_not_registered_at_replay_time")
                if payload.get("source_revision") != source_revisions[source_id]:
                    continue
                if payload.get("validation", {}).get("promotion_eligible") is not True:
                    raise IntegratedStoreError("unapproved_provider_batch_in_journal")
                raw_records = payload.get("records")
                if not isinstance(raw_records, list):
                    raise IntegratedStoreError("persisted_provider_records_malformed")
                for raw in raw_records:
                    if not isinstance(raw, dict):
                        raise IntegratedStoreError("persisted_provider_record_malformed")
                    item = dict(raw)
                    try:
                        item["quality_status"] = DataStatus(item["quality_status"])
                        record = DataRecord(**item)
                        record.validate()
                    except (KeyError, TypeError, ValueError) as exc:
                        raise IntegratedStoreError("persisted_provider_record_invalid") from exc
                    records.append(record)
            if len(page) < page_size:
                break
        return tuple(records)

    def fuse_persisted_gfimac_evidence(
        self, *, policies, as_of_utc: str, after_sequence: int = 0,
        page_size: int = 500, **kwargs,
    ):
        """Replay time-bounded provider records through strict GFIMAC source-health gates."""
        records = self.load_provider_records(
            as_of_utc=as_of_utc, after_sequence=after_sequence, page_size=page_size,
        )
        return self.fuse_evidence(
            records, policies=policies, as_of_utc=as_of_utc, **kwargs,
        )


def _report(path: Path) -> IntegratedBackupReport:
    if not path.is_file():
        raise IntegratedStoreError("integrated_backup_file_missing")
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise IntegratedStoreError("sqlite_integrity_check_failed")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
        required_tables = {"mgx_events", "source_events"}
        required_triggers = {
            "mgx_events_no_update", "mgx_events_no_delete",
            "source_events_no_update", "source_events_no_delete",
        }
        if not required_tables.issubset(tables):
            raise IntegratedStoreError("integrated_backup_missing_journal_table")
        if not required_triggers.issubset(triggers):
            raise IntegratedStoreError("integrated_backup_missing_append_only_trigger")
        store = MGXIntegratedStore(path)
        if not store.verify():
            raise IntegratedStoreError("integrated_backup_hash_chain_invalid")
        return IntegratedBackupReport(
            str(path), store.phase3.count, store.phase3.head_hash,
            store.sources.event_count, store.sources.head_hash, True,
        )
    except IntegratedStoreError:
        raise
    except (sqlite3.Error, Phase3StoreError, SourceHealthError, OSError, ValueError) as exc:
        raise IntegratedStoreError("integrated_backup_unreadable_or_invalid") from exc


def _publish_no_overwrite(temp: Path, target: Path) -> None:
    os.link(temp, target)
    temp.unlink()
    try:
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def create_verified_integrated_backup(
    store: MGXIntegratedStore, destination: str | Path
) -> IntegratedBackupReport:
    """Take one consistent SQLite snapshot containing both complete journals."""
    if not isinstance(store, MGXIntegratedStore):
        raise TypeError("store_must_be_MGXIntegratedStore")
    source = Path(store.path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("backup_destination_must_differ_from_live_store")
    if target.exists():
        raise IntegratedStoreError("backup_destination_exists_refusing_overwrite")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        source_conn = sqlite3.connect(store.path, timeout=10.0)
        backup_conn = sqlite3.connect(temp)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        report = _report(temp)
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), report.phase3_event_count, report.phase3_head_hash,
            report.source_event_count, report.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def verify_integrated_backup(path: str | Path) -> IntegratedBackupReport:
    """Verify SQLite integrity and both append-only hash chains."""
    return _report(Path(path).expanduser().resolve())


def restore_verified_integrated_backup(
    backup_path: str | Path, destination: str | Path
) -> IntegratedBackupReport:
    """Restore both journals to a new file; existing files are never overwritten."""
    source = Path(backup_path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("restore_destination_must_differ_from_backup")
    if target.exists():
        raise IntegratedStoreError("restore_destination_exists_refusing_overwrite")
    verified = verify_integrated_backup(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".restore", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        with source.open("rb") as src, temp.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        restored = _report(temp)
        expected = (
            verified.phase3_event_count, verified.phase3_head_hash,
            verified.source_event_count, verified.source_head_hash,
        )
        actual = (
            restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash,
        )
        if actual != expected:
            raise IntegratedStoreError("restored_journals_do_not_match_verified_backup")
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise



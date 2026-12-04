"""Explicit Phase 2 producer orchestration with durable Phase 3 journaling.

This façade invokes the existing Phase 2 domain services and persists their
actual typed return values. It is local research infrastructure only: it does
not authorize decisions, connect market providers, or execute orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from mgx.phase2_journal_bridge import record_phase2_result
from mgx.phase2_services import (
    AssetLifecycleRegistry,
    AssetStatus,
    Exposure,
    LiquidityCostInput,
    ModelCard,
    ModelRiskRegistry,
    ResearchLibrary,
    ScenarioShock,
    aggregate_exposures,
    estimate_execution_cost,
    run_scenario,
)
from mgx.phase3_runtime import Phase3Journal, StoredEvent


@dataclass(frozen=True)
class JournalContext:
    event_id: str
    subject_id: str
    actor_ref: str
    recorded_at_utc: str
    idempotency_key: str


class Phase2PersistenceError(RuntimeError):
    """Journal failure carrying the already-computed result for safe retry."""

    def __init__(self, service: str, context: JournalContext, result: Any):
        super().__init__(
            f"Phase 2 {service} result was computed but not journaled; "
            "retain result and retry persist_result with the same context"
        )
        self.service = service
        self.context = context
        self.result = result


class Phase2JournaledOrchestrator:
    """Call Phase 2 producers and append each returned result to Phase 3.

    The domain service remains authoritative for its own validation. Journal
    persistence happens immediately after the producer returns. These two
    stores are not a distributed transaction: if persistence fails, callers
    must retain the returned domain result and retry with the same context.
    """

    def __init__(self, journal: Phase3Journal) -> None:
        if not isinstance(journal, Phase3Journal):
            raise TypeError("journal must be a Phase3Journal")
        self.journal = journal

    def persist_result(
        self, service: str, context: JournalContext, result: Any,
    ) -> StoredEvent:
        """Retry persistence of an already-computed result without rerunning it."""
        if not isinstance(context, JournalContext):
            raise TypeError("context must be JournalContext")
        return record_phase2_result(
            self.journal,
            service=service,
            event_id=context.event_id,
            subject_id=context.subject_id,
            actor_ref=context.actor_ref,
            recorded_at_utc=context.recorded_at_utc,
            idempotency_key=context.idempotency_key,
            result=result,
        )

    def _persist(self, service: str, context: JournalContext, result: Any) -> StoredEvent:
        try:
            return self.persist_result(service, context, result)
        except Exception as exc:
            raise Phase2PersistenceError(service, context, result) from exc

    def asset_transition(
        self, registry: AssetLifecycleRegistry, *, context: JournalContext,
        asset_id: str, event_id: str, target: AssetStatus,
        occurred_at_utc: str, reason: str,
        legal_review_passed: bool = False,
        data_rights_verified: bool = False,
        instrument_identity_verified: bool = False,
    ) -> StoredEvent:
        result = registry.transition(
            asset_id=asset_id, event_id=event_id, target=target,
            occurred_at_utc=occurred_at_utc, reason=reason,
            legal_review_passed=legal_review_passed,
            data_rights_verified=data_rights_verified,
            instrument_identity_verified=instrument_identity_verified,
        )
        return self._persist("asset_lifecycle", context, result)

    def portfolio_exposure(
        self, exposures: Iterable[Exposure], *, context: JournalContext,
    ) -> StoredEvent:
        result = aggregate_exposures(exposures)
        return self._persist("portfolio_exposure", context, result)

    def stress_test(
        self, exposures: Iterable[Exposure], scenario: ScenarioShock, *,
        equity: float, context: JournalContext,
    ) -> StoredEvent:
        result = run_scenario(exposures, scenario, equity=equity)
        return self._persist("stress_testing", context, result)

    def execution_cost(
        self, inputs: LiquidityCostInput, *, context: JournalContext,
    ) -> StoredEvent:
        result = estimate_execution_cost(inputs)
        return self._persist("execution_cost", context, result)

    def model_risk(
        self, registry: ModelRiskRegistry, *, action: str,
        context: JournalContext, card: ModelCard | None = None,
        model_id: str | None = None, version: str | None = None,
    ) -> StoredEvent:
        actions = {
            "register": lambda: registry.register(card) if card is not None
                else (_ for _ in ()).throw(ValueError("register requires card")),
            "promote_to_validation": lambda: registry.promote_to_validation(
                model_id, version
            ),
            "approve_shadow_only": lambda: registry.approve_shadow_only(
                model_id, version
            ),
            "retire": lambda: registry.retire(model_id, version),
        }
        if action not in actions:
            raise ValueError("unsupported model-risk action")
        if action != "register" and (not model_id or not version):
            raise ValueError("model_id and version are required for this action")
        result = actions[action]()
        return self._persist("model_risk", context, result)

    def research_publish(
        self, library: ResearchLibrary, *, context: JournalContext,
        artifact_id: str, topic: str, as_of_utc: str,
        source_ids: Iterable[str], claims: Iterable[str],
        limitations: Iterable[str],
    ) -> StoredEvent:
        result = library.publish(
            artifact_id=artifact_id, topic=topic, as_of_utc=as_of_utc,
            source_ids=source_ids, claims=claims, limitations=limitations,
        )
        return self._persist("research_library", context, result)

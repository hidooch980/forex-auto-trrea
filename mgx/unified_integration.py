"""First unified MGX research entrypoint: validated MT5 quotes -> MIEDS -> OMNIBRAIN.

This is an integration slice, not a live agent runtime or an execution bridge.
It deliberately fails closed on empty, mixed-instrument, or non-FX input.
"""
from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256
import json
from typing import Iterable, Mapping

from mgx.financial_intelligence_architecture import (
    ENGINE_CONTRACTS,
    ImplementationState,
    ResearchDisposition,
    ResearchPacket,
    assert_no_execution_authority,
    evaluate_research_gate,
    validate_engine_registry,
)
from mgx.mieds import (
    DataVerdict,
    MarketFeedContract,
    MarketKind,
    load_quotes_from_phase3_journal,
)
from mgx.omnibrain_runtime import (
    EvidenceEnvelope,
    OmniBrainCoordinator,
)
from mgx.phase3_runtime import Phase3Journal


class UnifiedIntegrationError(ValueError):
    """Invalid or incomplete input at the unified research boundary."""


def _canonical_hash(value: object) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return sha256(payload).hexdigest()



def _engine_registry_snapshot() -> dict:
    """Expose the canonical 16-engine registry inside the one MGX run.

    This is inventory and readiness accounting, not an engine invocation.
    PARTIAL and POLICY_ONLY entries are never represented as deployed workers.
    """
    validate_engine_registry()
    rows = []
    for engine in ENGINE_CONTRACTS:
        if engine.implementation_state is ImplementationState.IMPLEMENTED:
            readiness = "IMPLEMENTED_REQUIRES_RUNTIME_BINDING"
        elif engine.implementation_state is ImplementationState.POLICY_ONLY:
            readiness = "POLICY_GATE_ONLY"
        elif engine.implementation_state is ImplementationState.PARTIAL:
            readiness = "PARTIAL_NOT_DISPATCHABLE"
        else:
            readiness = "NOT_IMPLEMENTED"
        rows.append({
            "engine_id": engine.engine_id,
            "name": engine.name,
            "canonical_owner": engine.canonical_owner,
            "implementation_state": engine.implementation_state.value,
            "integration_readiness": readiness,
            "existing_modules": list(engine.existing_modules),
            "required_inputs": list(engine.required_inputs),
            "outputs": list(engine.outputs),
            "hard_stops": list(engine.hard_stops),
            "duplicate_policy": engine.duplicate_policy,
        })
    digest = _canonical_hash(rows)
    counts = {
        state.value: sum(1 for row in rows if row["implementation_state"] == state.value)
        for state in ImplementationState
    }
    return {
        "registry_version": "canonical-16-engine-contracts",
        "registry_hash": digest,
        "engine_count": len(rows),
        "state_counts": counts,
        "engines": rows,
        "engines_invoked": False,
    }


def plan_fx_research_from_mt5(
    coordinator: OmniBrainCoordinator,
    journal: Phase3Journal,
    *,
    run_id: str,
    actor_ref: str,
    recorded_at_utc: str,
    as_of_utc: str,
    venue: str,
    timeframe: str,
    feed_contracts: Mapping[str, MarketFeedContract],
    max_age_seconds: int,
    requested_desk_ids: Iterable[str] = (),
) -> dict:
    """Load verified local MT5 quotes through MIEDS and create one OMNIBRAIN run.

    No agent is fabricated or invoked here. OMNIBRAIN receives a provenance-
    carrying envelope and creates auditable desk assignments. A single source
    remains insufficient for independent-source review and is flagged by the
    existing OMNIBRAIN quality gate.
    """
    if not isinstance(coordinator, OmniBrainCoordinator):
        raise UnifiedIntegrationError("omnibrain_coordinator_required")
    if not isinstance(journal, Phase3Journal):
        raise UnifiedIntegrationError("phase3_journal_required")
    for name, value in (("run_id", run_id), ("actor_ref", actor_ref),
                        ("venue", venue), ("timeframe", timeframe)):
        if not isinstance(value, str) or not value.strip():
            raise UnifiedIntegrationError(f"{name}_required")
    if not feed_contracts:
        raise UnifiedIntegrationError("explicit_feed_contracts_required")

    loaded = load_quotes_from_phase3_journal(
        journal, feed_contracts=feed_contracts, now_utc=as_of_utc,
        max_age_seconds=max_age_seconds,
    )
    if not loaded.quotes:
        raise UnifiedIntegrationError("no_validated_quotes_available")
    instruments = {quote.instrument_id for quote in loaded.quotes}
    if len(instruments) != 1:
        raise UnifiedIntegrationError("one_instrument_per_research_run_required")
    if any(quote.market_kind is not MarketKind.SPOT_FX for quote in loaded.quotes):
        raise UnifiedIntegrationError("fx_spot_quotes_required")
    if any(quote.quality is not DataVerdict.PASS or not quote.complete
           for quote in loaded.quotes):
        raise UnifiedIntegrationError("mieds_quote_validation_not_passed")

    quotes = sorted(
        (asdict(quote) for quote in loaded.quotes),
        key=lambda item: (
            item["source"]["source_id"],
            item["source"]["generated_at_utc"],
            item["bid"],
            item["ask"],
        ),
    )
    source_ids = tuple(sorted({
        quote["source"]["source_id"] for quote in quotes
    }))
    evidence_ids = tuple(
        "mt5-quote:" + _canonical_hash(quote) for quote in quotes
    )
    rights = {quote["source"]["rights_basis"] for quote in quotes}
    if len(rights) != 1:
        raise UnifiedIntegrationError("mixed_data_rights_basis_not_allowed")

    envelope = EvidenceEnvelope.from_mapping({
        "subject_id": next(iter(instruments)),
        "asset_class": "forex",
        "venue": venue,
        "timeframe": timeframe,
        "as_of_utc": as_of_utc,
        "source_ids": list(source_ids),
        "evidence_ids": list(evidence_ids),
        "dataset_hash": _canonical_hash(quotes),
        "quality_status": "PASS",
        "license_basis": next(iter(rights)),
        "fact_interpretation_separated": True,
    })
    result = coordinator.plan_research(
        run_id=run_id, actor_ref=actor_ref,
        recorded_at_utc=recorded_at_utc, envelope=envelope,
        requested_desk_ids=requested_desk_ids,
    )
    # C03 has a real, bounded intake capability today: persist the validated
    # quote observations as partial research. This is not a completed FX
    # dossier, independent-source comparison, or autonomous desk execution.
    assigned_desk_ids = {
        item["desk_id"] for item in result["plan"]["desk_assignments"]
    }
    if "C03" in assigned_desk_ids:
        quote_observations = []
        for quote, evidence_id in zip(quotes, evidence_ids):
            quote_observations.append({
                "evidence_id": evidence_id,
                "source_id": quote["source"]["source_id"],
                "generated_at_utc": quote["source"]["generated_at_utc"],
                "received_at_utc": quote["source"]["received_at_utc"],
                "bid": quote["bid"],
                "ask": quote["ask"],
                "mid": (quote["bid"] + quote["ask"]) / 2,
                "spread": quote["ask"] - quote["bid"],
            })
        coordinator.record_desk_output(
            run_id=run_id, desk_id="C03", actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc,
            output_id=f"fx-quote-intake:{run_id}",
            evidence_ids=evidence_ids,
            result={
                "observation_type": "validated_fx_quote_intake",
                "instrument_id": envelope.subject_id,
                "venue": venue,
                "timeframe": timeframe,
                "as_of_utc": as_of_utc,
                "quote_count": len(quote_observations),
                "quotes": quote_observations,
                "interpretation": "OBSERVATION_ONLY",
            },
            limitations=(
                "partial quote intake only; not a completed FX research dossier",
                "no OHLC history, technical structure, or candle-derived levels",
                "no configured independent-source reference or divergence threshold",
                "no autonomous agent or execution authority",
            ),
        )
        coordinator.update_desk_status(
            run_id=run_id, desk_id="C03", status="IN_PROGRESS",
            transition_id=f"fx-quote-intake:{run_id}:in-progress",
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            note="validated quote observations persisted; full FX dossier remains incomplete",
        )
    result["integration"] = {
        "path": ["PHASE3_JOURNAL", "MIEDS", "OMNIBRAIN"],
        "validated_quote_count": len(loaded.quotes),
        "skipped_quote_count": loaded.rows_skipped,
        "last_sequence": loaded.last_sequence,
        "source_count": len(source_ids),
        "agents_invoked": False,
        "engine_registry": _engine_registry_snapshot(),
        "execution_allowed": False,
    }
    return result



def plan_fx_candle_research_from_store(
    coordinator: OmniBrainCoordinator,
    store,
    *,
    run_id: str,
    actor_ref: str,
    recorded_at_utc: str,
    as_of_utc: str,
    venue: str,
    symbol: str,
    market_scope: str,
    policies: Mapping,
    pivot_left: int = 2,
    pivot_right: int = 2,
) -> dict:
    """Route persisted, fused MT5 OHLC evidence through the single MGX desk plan.

    C09 is completed only when the persisted-evidence pipeline returns a
    replayable analyst-review hypothesis report. A blocked or incomplete
    snapshot remains BLOCKED and never gets synthetic desk output.
    """
    if not isinstance(coordinator, OmniBrainCoordinator):
        raise UnifiedIntegrationError("omnibrain_coordinator_required")
    for field, value in (
        ("run_id", run_id), ("actor_ref", actor_ref), ("venue", venue),
        ("symbol", symbol), ("market_scope", market_scope),
    ):
        if not isinstance(value, str) or not value.strip():
            raise UnifiedIntegrationError(field + "_required")
    if not isinstance(policies, Mapping) or not policies:
        raise UnifiedIntegrationError("explicit_freshness_policies_required")

    from mgx.technical_research_pipeline import (
        TechnicalResearchPipelineError,
        discover_persisted_structure_hypotheses,
    )

    try:
        intake = discover_persisted_structure_hypotheses(
            store, symbol=symbol, asset_class="FX", market_scope=market_scope,
            policies=policies, as_of_utc=as_of_utc,
            pivot_left=pivot_left, pivot_right=pivot_right,
        )
    except TechnicalResearchPipelineError as exc:
        raise UnifiedIntegrationError("persisted_candle_research_failed") from exc

    snapshot = intake.snapshot
    records = tuple(snapshot.records)
    source_ids = tuple(sorted({item.source_id for item in records}))
    evidence_ids = tuple(snapshot.record_ids)
    rights = {item.rights_basis for item in records}
    timeframe = intake.generation.timeframe
    fusion = snapshot.fusion
    if fusion is None:
        raise UnifiedIntegrationError("candle_snapshot_fusion_unavailable")
    if not evidence_ids or not source_ids or len(rights) != 1 or timeframe is None:
        raise UnifiedIntegrationError("candle_snapshot_provenance_incomplete")
    if len(evidence_ids) != len(set(evidence_ids)):
        raise UnifiedIntegrationError("candle_snapshot_evidence_ids_not_unique")

    ready = snapshot.disposition == "READY_FOR_ANALYST_ASSEMBLY"
    quality = "PASS" if ready and snapshot.fusion.status == "VALID" else "QUARANTINED"
    envelope = EvidenceEnvelope.from_mapping({
        "subject_id": symbol,
        "asset_class": "forex",
        "venue": venue,
        "timeframe": timeframe,
        "as_of_utc": as_of_utc,
        "source_ids": list(source_ids),
        "evidence_ids": list(evidence_ids),
        "dataset_hash": snapshot.fusion.evidence_hash,
        "quality_status": quality,
        "license_basis": next(iter(rights)),
        "fact_interpretation_separated": True,
    })
    plan = coordinator.plan_research(
        run_id=run_id, actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
        envelope=envelope, requested_desk_ids=("C09", "C10"),
    )
    assignments = {item["desk_id"] for item in plan["plan"]["desk_assignments"]}
    if "C09" not in assignments:
        raise UnifiedIntegrationError("technical_structure_desk_not_assigned")

    coordinator.update_desk_status(
        run_id=run_id, desk_id="C09", status="IN_PROGRESS",
        transition_id=f"c09-candle-research:{run_id}:in-progress",
        actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
        note="persisted OHLC snapshot entered canonical technical discovery",
    )
    generation = intake.generation
    structural = intake.structural_generation
    if "C10" not in assignments:
        raise UnifiedIntegrationError("liquidity_smc_desk_not_assigned")
    hypotheses = [asdict(item) for item in generation.hypotheses]
    structural_hypotheses = (
        [asdict(item) for item in structural.hypotheses] if structural is not None else []
    )
    result = {
        "observation_type": "persisted_mt5_ohlc_technical_structure",
        "instrument_id": symbol,
        "venue": venue,
        "market_scope": market_scope,
        "timeframe": timeframe,
        "as_of_utc": snapshot.as_of_utc,
        "snapshot_disposition": snapshot.disposition,
        "fusion_status": snapshot.fusion.status,
        "evidence_hash": snapshot.fusion.evidence_hash,
        "record_count": len(records),
        "confirmed_pivot_count": generation.confirmed_pivot_count,
        "hypothesis_status": generation.status,
        "hypotheses": hypotheses,
        "structural_hypotheses": structural_hypotheses,
        "interpretation": "RESEARCH_HYPOTHESES_FOR_HUMAN_REVIEW",
        "human_review_required": True,
        "execution_allowed": False,
    }
    limitations = (
        "hypotheses are research candidates, not trade signals or entry instructions",
        "trendline and pivot output does not establish a validated strategy or profitability",
        "no autonomous agent, broker action, account access or execution authority",
        "source identity and historical coverage remain limited to the reviewed local export evidence",
    )
    if (ready and fusion.status == "VALID"
            and generation.status == "HYPOTHESES_FOR_HUMAN_REVIEW"
            and bool(generation.hypotheses)):
        coordinator.record_desk_output(
            run_id=run_id, desk_id="C09", actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc,
            output_id=f"c09-candle-research:{run_id}",
            evidence_ids=evidence_ids, result=result, limitations=limitations,
        )
        coordinator.update_desk_status(
            run_id=run_id, desk_id="C09", status="COMPLETED",
            transition_id=f"c09-candle-research:{run_id}:completed",
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            note="persisted evidence replayed; hypotheses recorded for human review",
        )
        desk_state = "COMPLETED"
    else:
        coordinator.update_desk_status(
            run_id=run_id, desk_id="C09", status="BLOCKED",
            transition_id=f"c09-candle-research:{run_id}:blocked",
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            note="persisted evidence quality or technical hypothesis gate did not pass",
        )
        desk_state = "BLOCKED"

    # C10 consumes only the structural hypotheses derived from the same
    # persisted/fused snapshot. This is an order-block research slice, not a
    # complete liquidity/SMC desk or an execution recommendation.
    c10_result = {
        "observation_type": "persisted_ohlc_order_block_research",
        "instrument_id": symbol,
        "venue": venue,
        "market_scope": market_scope,
        "timeframe": timeframe,
        "as_of_utc": snapshot.as_of_utc,
        "fusion_status": fusion.status,
        "evidence_hash": fusion.evidence_hash,
        "record_count": len(records),
        "hypothesis_count": len(structural_hypotheses),
        "hypotheses": structural_hypotheses,
        "rejected_structure_count": (
            structural.rejected_structure_count if structural is not None else 0
        ),
        "limitations": list(structural.limitations) if structural is not None else [
            "structural report unavailable because persisted snapshot was not ready"
        ],
        "interpretation": "ORDER_BLOCK_RESEARCH_CANDIDATES_ONLY",
        "human_review_required": True,
        "execution_allowed": False,
    }
    c10_ready = (
        ready and fusion.status == "VALID" and structural is not None
        and structural.execution_allowed is False
        and structural.human_review_required is True
    )
    coordinator.update_desk_status(
        run_id=run_id, desk_id="C10", status="IN_PROGRESS",
        transition_id=f"c10-ob-research:{run_id}:in-progress",
        actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
        note="same persisted GFIMAC snapshot entered bounded order-block research",
    )
    if c10_ready:
        coordinator.record_desk_output(
            run_id=run_id, desk_id="C10", actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc,
            output_id=f"c10-ob-research:{run_id}",
            evidence_ids=evidence_ids, result=c10_result,
            limitations=tuple(c10_result["limitations"]) + (
                "order-block detection is a partial SMC capability, not a complete liquidity desk",
                "no liquidity sweep, order-flow, tick-path or executable depth claim is made",
                "no entry, stop, target, score, position size or trade authorization is produced",
            ),
        )
        coordinator.update_desk_status(
            run_id=run_id, desk_id="C10", status="COMPLETED",
            transition_id=f"c10-ob-research:{run_id}:completed",
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            note="persisted order-block hypotheses or a valid empty finding recorded",
        )
        c10_state = "COMPLETED"
    else:
        coordinator.update_desk_status(
            run_id=run_id, desk_id="C10", status="BLOCKED",
            transition_id=f"c10-ob-research:{run_id}:blocked",
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            note="persisted evidence quality or structural report gate did not pass",
        )
        c10_state = "BLOCKED"

    return {
        "plan": plan["plan"],
        "technical_research": result,
        "liquidity_smc_research": c10_result,
        "desk_status": desk_state,
        "desk_statuses": {"C09": desk_state, "C10": c10_state},
        "integration": {
            "path": ["GFIMAC_PERSISTED_STORE", "EVIDENCE_FUSION",
                     "TECHNICAL_RESEARCH_PIPELINE", "OMNIBRAIN_C09", "OMNIBRAIN_C10"],
            "evidence_ids": list(evidence_ids),
            "agents_invoked": False,
            "human_review_required": True,
            "execution_allowed": False,
        },
    }


def finalize_mgx_research_decision(
    coordinator: OmniBrainCoordinator,
    *,
    run_id: str,
    decision_id: str,
    actor_ref: str,
    recorded_at_utc: str,
    packet: ResearchPacket,
    candidate_direction: str,
) -> dict:
    """Persist the single MGX research decision after all declared gates.

    This is a research disposition only. BUY/SELL remain candidates for human
    review; neither this function nor its journal event can authorize an order.
    """
    if not isinstance(coordinator, OmniBrainCoordinator):
        raise UnifiedIntegrationError("omnibrain_coordinator_required")
    if not isinstance(packet, ResearchPacket):
        raise UnifiedIntegrationError("validated_research_packet_required")
    direction = str(candidate_direction).strip().upper()
    if direction not in {"BUY", "SELL", "WAIT", "NO_TRADE"}:
        raise UnifiedIntegrationError("candidate_direction_invalid")
    for name, value in (("run_id", run_id), ("decision_id", decision_id),
                        ("actor_ref", actor_ref)):
        if not isinstance(value, str) or not value.strip():
            raise UnifiedIntegrationError(f"{name}_required")

    events = coordinator._all_events()
    plans = [
        event for event in events
        if event.event_type == "omnibrain_run"
        and event.payload.get("run_id") == run_id
    ]
    if len(plans) != 1:
        raise UnifiedIntegrationError("research_run_not_found_or_ambiguous")
    plan = plans[0].payload
    if packet.instrument_id != plan.get("subject_id"):
        raise UnifiedIntegrationError("decision_instrument_does_not_match_research_run")
    if packet.timeframe != plan.get("timeframe"):
        raise UnifiedIntegrationError("decision_timeframe_does_not_match_research_run")
    if packet.as_of_utc != plan.get("as_of_utc"):
        raise UnifiedIntegrationError("decision_snapshot_time_mismatch")
    plan_dataset_hash = plan.get("dataset_hash", "")
    if isinstance(plan_dataset_hash, str) and plan_dataset_hash.startswith("sha256:"):
        plan_dataset_hash = plan_dataset_hash[7:]
    if packet.dataset_hash != plan_dataset_hash:
        raise UnifiedIntegrationError("decision_dataset_hash_mismatch")
    if set(packet.source_ids) != set(plan.get("source_ids", ())):
        raise UnifiedIntegrationError("decision_source_lineage_mismatch")
    if set(packet.evidence_ids) != set(plan.get("evidence_ids", ())):
        raise UnifiedIntegrationError("decision_evidence_lineage_mismatch")

    gate = evaluate_research_gate(packet)
    assert_no_execution_authority(gate)

    required_desk_ids = {
        item["desk_id"] for item in plan.get("desk_assignments", [])
    }
    plan_evidence_ids = set(plan.get("evidence_ids", ()))
    completed_outputs = set()
    for event in events:
        if (event.event_type != "omnibrain_desk_output"
                or event.payload.get("run_id") != run_id):
            continue
        output_evidence = event.payload.get("evidence_ids")
        if (isinstance(output_evidence, list) and output_evidence
                and all(isinstance(item, str) and item for item in output_evidence)
                and len(output_evidence) == len(set(output_evidence))
                and set(output_evidence).issubset(plan_evidence_ids)):
            completed_outputs.add(event.payload.get("desk_id"))
    latest_status = {}
    for event in events:
        if (event.event_type == "omnibrain_task_status"
                and event.payload.get("run_id") == run_id):
            latest_status[event.payload.get("desk_id")] = event.payload.get("status")
    completed_desk_ids = required_desk_ids.intersection(completed_outputs).intersection(
        desk_id for desk_id, status in latest_status.items() if status == "COMPLETED"
    )
    missing_desk_ids = tuple(sorted(required_desk_ids - completed_desk_ids))
    desk_coverage_complete = not missing_desk_ids

    if (direction == "NO_TRADE" or gate.disposition in {
        ResearchDisposition.BLOCKED_BY_RISK,
        ResearchDisposition.BLOCKED_BY_PROP_RULES,
        ResearchDisposition.CONFLICTED_NO_TRADE,
        ResearchDisposition.REJECT,
    }):
        disposition = "NO_TRADE"
        research_direction = "NO_TRADE"
    elif (direction == "WAIT" or gate.disposition in {
        ResearchDisposition.INSUFFICIENT_DATA,
        ResearchDisposition.WAIT,
    } or not desk_coverage_complete):
        disposition = "WAIT"
        research_direction = "WAIT"
    else:
        disposition = "READY_FOR_HUMAN_REVIEW"
        research_direction = direction

    payload = {
        "run_id": run_id,
        "decision_id": decision_id,
        "instrument_id": packet.instrument_id,
        "timeframe": packet.timeframe,
        "as_of_utc": packet.as_of_utc,
        "dataset_hash": packet.dataset_hash,
        "source_ids": list(packet.source_ids),
        "evidence_ids": list(packet.evidence_ids),
        "candidate_direction": direction,
        "research_direction": research_direction,
        "disposition": disposition,
        "gate_disposition": gate.disposition.value,
        "gate_reasons": list(gate.reasons),
        "required_desk_count": len(required_desk_ids),
        "completed_desk_count": len(completed_desk_ids),
        "completed_desk_ids": sorted(completed_desk_ids),
        "missing_desk_ids": list(missing_desk_ids),
        "desk_coverage_complete": desk_coverage_complete,
        "risk_disposition": packet.risk_disposition,
        "prop_firm_account": packet.prop_firm_account,
        "prop_compliance_disposition": packet.prop_compliance_disposition,
        "strategy_validation": packet.strategy_validation,
        "cost_model_complete": packet.cost_model_complete,
        "adversarial_review_complete": packet.adversarial_review_complete,
        "material_conflict": packet.material_conflict,
        "human_approval_required": True,
        "execution_allowed": False,
    }
    digest = _canonical_hash(payload)
    event = coordinator.journal.append(
        event_id=f"omnibrain-decision:{decision_id}",
        event_type="omnibrain_final_decision",
        subject_id=packet.instrument_id,
        actor_ref=actor_ref,
        recorded_at_utc=recorded_at_utc,
        idempotency_key=f"omnibrain-decision:{decision_id}",
        payload={**payload, "decision_hash": digest},
    )
    return {
        "decision": {**payload, "decision_hash": digest},
        "sequence": event.sequence,
        "event_hash": event.event_hash,
        "execution_allowed": False,
    }

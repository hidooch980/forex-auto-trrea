"""MIEDS opportunity assembly bound to persisted GFIMAC evidence.

The caller supplies an analyst-authored opportunity hypothesis and explicit
price/risk fields. This module binds its evidence to accepted journal records,
evaluates the supplied IANA session calendar, and delegates to the canonical
store-owned MIEDS scanner. It does not derive prices or create trade orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from typing import Iterable, Mapping

from mgx.mieds import (
    DataVerdict,
    Evidence,
    MIEDSError,
    Opportunity,
    OpportunityScanReport,
    SetupState,
    persist_lifecycle_event,
    transition_setup,
)
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.session_calendar import (
    SessionCalendarError,
    SessionDefinition,
    SessionSnapshot,
    evaluate_sessions,
)


class OpportunityAssemblyError(ValueError):
    """Opportunity cannot be safely bound to persisted evidence."""


@dataclass(frozen=True)
class OpportunityAssemblyResult:
    opportunity: Opportunity
    session_snapshot: SessionSnapshot
    scan_report: OpportunityScanReport
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise OpportunityAssemblyError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OpportunityAssemblyError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None or parsed.utcoffset().total_seconds() != 0:
        raise OpportunityAssemblyError(f"{field}_must_be_utc")
    return parsed


def _record_evidence(record, *, counter: bool) -> Evidence:
    timeframe = record.confidence_metadata.get("timeframe")
    if timeframe is not None and (not isinstance(timeframe, str) or not timeframe.strip()):
        raise OpportunityAssemblyError("record_timeframe_metadata_invalid")
    try:
        statement = json.dumps(
            {"value": record.value, "unit": record.unit,
             "quality_status": record.quality_status.value,
             "market_scope": record.market_scope,
             "source_version": record.source_version},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise OpportunityAssemblyError("persisted_record_value_not_canonical_json") from exc
    return Evidence(
        evidence_id=record.record_id,
        category=record.category,
        statement=statement,
        source_ids=(record.source_id,),
        observed_at_utc=record.event_time_utc,
        timeframe=timeframe,
        verdict=DataVerdict.PASS,
        is_counter_evidence=counter,
    )


def assemble_persisted_opportunity(
    store,
    snapshot: PersistedEvidenceSnapshot,
    draft: Opportunity,
    *,
    supporting_record_ids: tuple[str, ...],
    counter_record_ids: tuple[str, ...] = (),
    session_definitions: Iterable[SessionDefinition],
    now_utc: str,
    trigger_confirmed: bool,
    max_age_seconds: int = 300,
) -> OpportunityAssemblyResult:
    """Bind an analyst hypothesis to accepted persisted records and scan it.

    A draft must contain no caller-authored Evidence objects. All evidence is
    reconstructed from the snapshot's DataRecord objects. Risk and prop gates
    remain mandatory MIEDS inputs and are not weakened by this function.
    """
    if snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
        raise OpportunityAssemblyError("persisted_evidence_snapshot_not_ready")
    if snapshot.execution_allowed or not snapshot.human_review_required:
        raise OpportunityAssemblyError("snapshot_authority_invariant_failed")
    if not isinstance(draft, Opportunity):
        raise OpportunityAssemblyError("draft_must_be_mieds_opportunity")
    if draft.supporting_evidence or draft.contradictory_evidence:
        raise OpportunityAssemblyError("draft_must_not_supply_unbound_evidence")
    if draft.data_verdict is not DataVerdict.PASS or draft.entry_map is None:
        raise OpportunityAssemblyError("validated_data_and_entry_map_required")
    if draft.instrument_id != snapshot.symbol:
        raise OpportunityAssemblyError("opportunity_symbol_mismatch")
    if _utc(draft.as_of_utc, "opportunity_as_of_utc") != _utc(snapshot.as_of_utc, "snapshot_as_of_utc"):
        raise OpportunityAssemblyError("opportunity_and_evidence_cutoffs_must_match")
    now = _utc(now_utc, "now_utc")
    if now < _utc(snapshot.as_of_utc, "snapshot_as_of_utc"):
        raise OpportunityAssemblyError("now_before_evidence_snapshot")
    if not isinstance(trigger_confirmed, bool):
        raise OpportunityAssemblyError("trigger_confirmation_must_be_boolean")
    for name, ids in (("supporting_record_ids", supporting_record_ids),
                      ("counter_record_ids", counter_record_ids)):
        if not isinstance(ids, tuple) or any(not isinstance(item, str) or not item.strip() for item in ids):
            raise OpportunityAssemblyError(f"{name}_must_be_nonempty_string_tuple")
        if len(ids) != len(set(ids)):
            raise OpportunityAssemblyError(f"{name}_must_be_unique")
    if not supporting_record_ids:
        raise OpportunityAssemblyError("at_least_one_supporting_record_required")
    if set(supporting_record_ids).intersection(counter_record_ids):
        raise OpportunityAssemblyError("record_cannot_be_both_supporting_and_counter")
    by_id = {record.record_id: record for record in snapshot.records}
    selected_ids = set(supporting_record_ids).union(counter_record_ids)
    if selected_ids.difference(by_id):
        raise OpportunityAssemblyError("evidence_record_not_in_persisted_snapshot")
    if selected_ids.difference(snapshot.record_ids):
        raise OpportunityAssemblyError("evidence_record_id_not_in_snapshot_manifest")

    supporting = tuple(_record_evidence(by_id[item], counter=False)
                       for item in supporting_record_ids)
    counter = tuple(_record_evidence(by_id[item], counter=True)
                    for item in counter_record_ids)
    bound = Opportunity(
        **{
            **draft.__dict__,
            "supporting_evidence": supporting,
            "contradictory_evidence": counter,
        }
    )
    try:
        definitions = tuple(session_definitions)
        if not definitions:
            raise OpportunityAssemblyError("explicit_session_definitions_required")
        session_snapshot = evaluate_sessions(definitions, now)
    except SessionCalendarError as exc:
        raise OpportunityAssemblyError("session_calendar_invalid") from exc

    report = store.scan_opportunities(
        (bound,),
        now_utc=now.isoformat().replace("+00:00", "Z"),
        trigger_confirmations={bound.opportunity_id: trigger_confirmed},
        session_open_by_opportunity={
            bound.opportunity_id: bool(session_snapshot.open_session_ids)
        },
        max_age_seconds=max_age_seconds,
    )
    return OpportunityAssemblyResult(
        opportunity=bound,
        session_snapshot=session_snapshot,
        scan_report=report,
        human_review_required=True,
        execution_allowed=False,
    )



def persist_opportunity_assembly(store, result: OpportunityAssemblyResult, *, actor_ref: str):
    """Append an idempotent DISCOVERED lifecycle event to the Phase 3 journal.

    actor_ref is an audit attribution label only; this function does not
    authenticate the actor or grant approval authority.
    """
    if not isinstance(result, OpportunityAssemblyResult):
        raise OpportunityAssemblyError("assembly_result_required")
    if not isinstance(actor_ref, str) or not actor_ref.strip():
        raise OpportunityAssemblyError("audit_actor_ref_required")
    evidence_ids = tuple(sorted(
        item.evidence_id
        for item in result.opportunity.supporting_evidence
        + result.opportunity.contradictory_evidence
    ))
    event = transition_setup(
        opportunity_id=result.opportunity.opportunity_id,
        previous=None,
        new=SetupState.DISCOVERED,
        occurred_at_utc=result.session_snapshot.as_of_utc,
        reason="persisted_evidence_opportunity_assembled",
        evidence_ids=evidence_ids,
    )
    try:
        journal = store.phase3
    except AttributeError as exc:
        raise OpportunityAssemblyError("phase3_journal_unavailable") from exc
    return persist_lifecycle_event(journal, event, actor_ref=actor_ref)

"""Operational OMNIBRAIN coordinator built on the local Phase 3 journal.

The coordinator routes research work and validates provenance. It does not run
LLMs, fetch external data, create market facts, recommend trades or execute orders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import sqlite3
from typing import Any, Iterable

from mgx.omnibrain import (
    COMMAND_DESKS, ReviewAssessment, ReviewDisposition, evaluate_review,
    forecast_review_metrics,
)
from mgx.phase3_runtime import IdempotencyConflict, Phase3Journal, Phase3StoreError, StoredEvent


class OmniBrainValidationError(ValueError):
    """Invalid research envelope, routing request or forecast lifecycle action."""


def _utc(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OmniBrainValidationError("timestamp_utc_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OmniBrainValidationError("timestamp_must_be_iso8601_utc") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OmniBrainValidationError("timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _required_text(value: str, field: str, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise OmniBrainValidationError(f"{field}_must_be_nonempty_and_at_most_{limit}_chars")
    return value.strip()


def _digest(value: str, field: str) -> str:
    value = _required_text(value, field, 128)
    if len(value) not in (64, 71) or (value.startswith("sha256:") and len(value) != 71):
        raise OmniBrainValidationError(f"{field}_must_be_sha256")
    raw = value[7:] if value.startswith("sha256:") else value
    try:
        int(raw, 16)
    except ValueError as exc:
        raise OmniBrainValidationError(f"{field}_must_be_sha256") from exc
    return "sha256:" + raw.lower()


@dataclass(frozen=True)
class EvidenceEnvelope:
    subject_id: str
    asset_class: str
    venue: str
    timeframe: str
    as_of_utc: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_hash: str
    quality_status: str
    license_basis: str
    fact_interpretation_separated: bool

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "EvidenceEnvelope":
        if not isinstance(value, dict):
            raise OmniBrainValidationError("evidence_envelope_must_be_object")
        def ids(name: str) -> tuple[str, ...]:
            raw = value.get(name)
            if not isinstance(raw, (list, tuple)) or not raw:
                raise OmniBrainValidationError(f"{name}_must_be_nonempty_list")
            result = tuple(_required_text(item, name, 160) for item in raw)
            if len(result) != len(set(result)):
                raise OmniBrainValidationError(f"{name}_must_be_unique")
            return result
        asset_class = _required_text(value.get("asset_class"), "asset_class", 40).lower()
        if asset_class not in {"forex", "crypto", "equities", "indices", "fixed_income", "commodities", "macro", "multi_asset"}:
            raise OmniBrainValidationError("unsupported_asset_class")
        quality = _required_text(value.get("quality_status"), "quality_status", 20).upper()
        if quality not in {"PASS", "QUARANTINED", "FAIL", "UNKNOWN"}:
            raise OmniBrainValidationError("invalid_quality_status")
        separated = value.get("fact_interpretation_separated")
        if type(separated) is not bool:
            raise OmniBrainValidationError("fact_interpretation_separated_must_be_boolean")
        return cls(
            subject_id=_required_text(value.get("subject_id"), "subject_id"),
            asset_class=asset_class,
            venue=_required_text(value.get("venue"), "venue", 120),
            timeframe=_required_text(value.get("timeframe"), "timeframe", 40),
            as_of_utc=_utc(value.get("as_of_utc")),
            source_ids=ids("source_ids"),
            evidence_ids=ids("evidence_ids"),
            dataset_hash=_digest(value.get("dataset_hash"), "dataset_hash"),
            quality_status=quality,
            license_basis=_required_text(value.get("license_basis"), "license_basis", 300),
            fact_interpretation_separated=separated,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


ASSET_CLASS_DESKS = {
    "forex": {"C01", "C02", "C03", "C07", "C09", "C10", "C11", "C14", "C15", "C18", "C19", "C20", "C22", "C23", "C24"},
    "crypto": {"C04", "C09", "C10", "C11", "C12", "C14", "C15", "C16", "C17", "C18", "C19", "C20", "C22", "C23", "C24"},
    "equities": {"C05", "C08", "C09", "C11", "C13", "C14", "C16", "C17", "C18", "C19", "C22", "C23", "C24"},
    "indices": {"C08", "C01", "C02", "C07", "C09", "C11", "C14", "C15", "C18", "C19", "C22", "C23", "C24"},
    "fixed_income": {"C01", "C02", "C06", "C11", "C13", "C14", "C15", "C17", "C18", "C19", "C22", "C23", "C24"},
    "commodities": {"C01", "C02", "C07", "C09", "C11", "C14", "C15", "C18", "C19", "C22", "C23", "C24"},
    "macro": {"C01", "C02", "C06", "C07", "C11", "C14", "C15", "C17", "C18", "C23", "C24"},
    "multi_asset": {desk.desk_id for desk in COMMAND_DESKS},
}


class OmniBrainCoordinator:
    """Routes research, stores evidence and tracks forecast lifecycle."""

    def __init__(self, journal: Phase3Journal):
        if not isinstance(journal, Phase3Journal):
            raise OmniBrainValidationError("a_file_backed_phase3_journal_is_required")
        self.journal = journal
        self._desks = {desk.desk_id: desk for desk in COMMAND_DESKS}

    def _all_events(self) -> tuple[StoredEvent, ...]:
        events = []
        cursor = 0
        while True:
            page = self.journal.list_events(after_sequence=cursor, limit=1000)
            events.extend(page)
            if len(page) < 1000:
                return tuple(events)
            cursor = page[-1].sequence

    def plan_research(self, *, run_id: str, actor_ref: str, recorded_at_utc: str,
                      envelope: EvidenceEnvelope,
                      requested_desk_ids: Iterable[str] = ()) -> dict[str, Any]:
        run_id = _required_text(run_id, "run_id", 150)
        actor_ref = _required_text(actor_ref, "actor_ref")
        recorded_at_utc = _utc(recorded_at_utc)
        if not isinstance(envelope, EvidenceEnvelope):
            raise OmniBrainValidationError("validated_evidence_envelope_required")
        envelope = EvidenceEnvelope.from_mapping(envelope.to_dict())
        requested = tuple(requested_desk_ids)
        if requested:
            if len(requested) != len(set(requested)) or any(x not in self._desks for x in requested):
                raise OmniBrainValidationError("requested_desk_ids_invalid_or_duplicate")
            selected = set(requested)
        else:
            selected = set(ASSET_CLASS_DESKS[envelope.asset_class])
        # Every plan has explicit data quality, portfolio risk, security and
        # adversarial challenge coverage, regardless of requested domain desks.
        selected.update({"C11", "C18", "C23"})
        ordered = [desk for desk in COMMAND_DESKS if desk.desk_id in selected]
        quality_flags = []
        if envelope.quality_status != "PASS":
            quality_flags.append("data_quality_not_passed")
        if not envelope.fact_interpretation_separated:
            quality_flags.append("fact_interpretation_not_separated")
        if len(envelope.source_ids) < 2:
            quality_flags.append("source_count_below_two")
        plan = {
            "run_id": run_id,
            "subject_id": envelope.subject_id,
            "asset_class": envelope.asset_class,
            "venue": envelope.venue,
            "timeframe": envelope.timeframe,
            "as_of_utc": envelope.as_of_utc,
            "dataset_hash": envelope.dataset_hash,
            "source_ids": list(envelope.source_ids),
            "evidence_ids": list(envelope.evidence_ids),
            "quality_status": envelope.quality_status,
            "license_basis": envelope.license_basis,
            "desk_assignments": [
                {"desk_id": d.desk_id, "desk_name": d.name,
                 "primary_department_id": d.primary_department_id,
                 "supporting_department_ids": list(d.supporting_department_ids),
                 "required_evidence": list(d.evidence_contract),
                 "deliverables": list(d.deliverables),
                 "hard_stops": list(d.hard_stops), "status": "PENDING"}
                for d in ordered
            ],
            "mandatory_review_roles": ["independent_critic", "risk_veto_officer", "human_owner"],
            "quality_flags": quality_flags,
            "execution_allowed": False,
            "runtime_agents_available": False,
        }
        event = self.journal.append(
            event_id=f"omnibrain-plan:{run_id}", event_type="omnibrain_run",
            subject_id=envelope.subject_id, actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc, idempotency_key=f"omnibrain-plan:{run_id}",
            payload=plan,
        )
        return {"plan": plan, "sequence": event.sequence, "event_hash": event.event_hash}

    def record_desk_output(self, *, run_id: str, desk_id: str, actor_ref: str,
                           recorded_at_utc: str, output_id: str,
                           evidence_ids: Iterable[str], result: dict[str, Any],
                           limitations: Iterable[str]) -> StoredEvent:
        run_id = _required_text(run_id, "run_id")
        if desk_id not in self._desks:
            raise OmniBrainValidationError("unknown_desk_id")
        plans = [event for event in self._all_events()
                 if event.event_type == "omnibrain_run" and event.payload.get("run_id") == run_id]
        if len(plans) != 1:
            raise OmniBrainValidationError("research_run_not_found_or_ambiguous")
        assigned = {item["desk_id"] for item in plans[0].payload.get("desk_assignments", [])}
        if desk_id not in assigned:
            raise OmniBrainValidationError("desk_not_assigned_to_research_run")
        if not isinstance(result, dict) or not result:
            raise OmniBrainValidationError("desk_result_must_be_nonempty_object")
        evidence = tuple(_required_text(x, "evidence_id", 160) for x in evidence_ids)
        limits = tuple(_required_text(x, "limitation", 300) for x in limitations)
        if not evidence or not limits:
            raise OmniBrainValidationError("desk_output_requires_evidence_and_limitations")
        if len(evidence) != len(set(evidence)):
            raise OmniBrainValidationError("desk_output_evidence_ids_must_be_unique")
        allowed_evidence = set(plans[0].payload.get("evidence_ids", ()))
        if not set(evidence).issubset(allowed_evidence):
            raise OmniBrainValidationError("desk_output_evidence_not_in_research_run")
        return self.journal.append(
            event_id=f"omnibrain-output:{_required_text(output_id, 'output_id')}",
            event_type="omnibrain_desk_output", subject_id=run_id,
            actor_ref=_required_text(actor_ref, "actor_ref"),
            recorded_at_utc=_utc(recorded_at_utc),
            idempotency_key=f"omnibrain-output:{output_id}",
            payload={"run_id": run_id, "desk_id": desk_id,
                     "evidence_ids": list(evidence), "result": result,
                     "limitations": list(limits), "execution_allowed": False},
        )

    def update_desk_status(self, *, run_id: str, desk_id: str, status: str,
                           transition_id: str, actor_ref: str, recorded_at_utc: str,
                           note: str) -> StoredEvent:
        run_id = _required_text(run_id, "run_id", 150)
        transition_id = _required_text(transition_id, "transition_id", 150)
        status = _required_text(status, "status", 20).upper()
        note = _required_text(note, "note", 500)
        actor_ref = _required_text(actor_ref, "actor_ref")
        recorded_at_utc = _utc(recorded_at_utc)
        if status not in {"IN_PROGRESS", "BLOCKED", "COMPLETED"}:
            raise OmniBrainValidationError("unsupported_desk_status")
        if desk_id not in self._desks:
            raise OmniBrainValidationError("unknown_desk_id")
        events = self._all_events()
        existing_transition = [e for e in events if e.event_id == f"omnibrain-status:{transition_id}"]
        if existing_transition:
            event = existing_transition[0]
            expected = {"run_id": run_id, "desk_id": desk_id, "status": status, "note": note}
            if event.payload != expected:
                raise OmniBrainValidationError("transition_id_reused_with_different_request")
            return event
        plans = [e for e in events if e.event_type == "omnibrain_run"
                 and e.payload.get("run_id") == run_id]
        if len(plans) != 1:
            raise OmniBrainValidationError("research_run_not_found_or_ambiguous")
        assignments = {item["desk_id"] for item in plans[0].payload.get("desk_assignments", [])}
        if desk_id not in assignments:
            raise OmniBrainValidationError("desk_not_assigned_to_research_run")
        history = [e for e in events if e.event_type == "omnibrain_task_status"
                   and e.payload.get("run_id") == run_id and e.payload.get("desk_id") == desk_id]
        current = history[-1].payload["status"] if history else "PENDING"
        allowed = {
            "PENDING": {"IN_PROGRESS", "BLOCKED"},
            "IN_PROGRESS": {"COMPLETED", "BLOCKED"},
            "BLOCKED": {"IN_PROGRESS"},
            "COMPLETED": set(),
        }
        if status not in allowed[current]:
            raise OmniBrainValidationError(f"invalid_status_transition:{current}_to_{status}")
        if status == "COMPLETED":
            plan_evidence_ids = set(plans[0].payload.get("evidence_ids", ()))
            has_bound_output = any(
                e.event_type == "omnibrain_desk_output"
                and e.payload.get("run_id") == run_id
                and e.payload.get("desk_id") == desk_id
                and isinstance(e.payload.get("evidence_ids"), list)
                and bool(e.payload.get("evidence_ids"))
                and all(isinstance(item, str) and item for item in e.payload["evidence_ids"])
                and len(e.payload["evidence_ids"]) == len(set(e.payload["evidence_ids"]))
                and set(e.payload["evidence_ids"]).issubset(plan_evidence_ids)
                for e in events
            )
            if not has_bound_output:
                raise OmniBrainValidationError("desk_output_with_run_bound_evidence_required_before_completion")
        return self.journal.append(
            event_id=f"omnibrain-status:{transition_id}",
            event_type="omnibrain_task_status", subject_id=run_id,
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            idempotency_key=f"omnibrain-status:{transition_id}",
            payload={"run_id": run_id, "desk_id": desk_id, "status": status, "note": note},
        )

    def record_forecast(self, *, forecast_id: str, subject_id: str, actor_ref: str,
                        recorded_at_utc: str, horizon: str, event_definition: str,
                        probability: float, source_ids: Iterable[str],
                        dataset_hash: str, baseline_probability: float) -> StoredEvent:
        for name, value in (("probability", probability), ("baseline_probability", baseline_probability)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise OmniBrainValidationError(f"{name}_must_be_between_zero_and_one")
        sources = tuple(_required_text(x, "source_id", 160) for x in source_ids)
        if not sources:
            raise OmniBrainValidationError("forecast_requires_source_ids")
        if len(sources) != len(set(sources)):
            raise OmniBrainValidationError("forecast_source_ids_must_be_unique")
        return self.journal.append(
            event_id=f"omnibrain-forecast:{_required_text(forecast_id, 'forecast_id')}",
            event_type="omnibrain_forecast", subject_id=_required_text(subject_id, "subject_id"),
            actor_ref=_required_text(actor_ref, "actor_ref"),
            recorded_at_utc=_utc(recorded_at_utc),
            idempotency_key=f"omnibrain-forecast:{forecast_id}",
            payload={"forecast_id": forecast_id, "horizon": _required_text(horizon, "horizon", 80),
                     "event_definition": _required_text(event_definition, "event_definition", 500),
                     "probability": float(probability), "baseline_probability": float(baseline_probability),
                     "source_ids": list(sources), "dataset_hash": _digest(dataset_hash, "dataset_hash"),
                     "status": "OPEN", "execution_allowed": False},
        )

    def resolve_forecast(self, *, forecast_id: str, outcome: int, actor_ref: str,
                         recorded_at_utc: str, resolution_source_ids: Iterable[str],
                         resolution_note: str = "independently reviewed") -> StoredEvent:
        forecast_id = _required_text(forecast_id, "forecast_id", 150)
        if type(outcome) is not int or outcome not in (0, 1):
            raise OmniBrainValidationError("outcome_must_be_binary_integer")
        events = self._all_events()
        forecasts = [e for e in events if e.event_type == "omnibrain_forecast"
                     and e.payload.get("forecast_id") == forecast_id]
        if len(forecasts) != 1:
            raise OmniBrainValidationError("forecast_not_found_or_ambiguous")
        if any(e.event_type == "omnibrain_forecast_resolution"
               and e.payload.get("forecast_id") == forecast_id for e in events):
            raise OmniBrainValidationError("forecast_already_resolved")
        sources = tuple(_required_text(x, "resolution_source_id", 160) for x in resolution_source_ids)
        if not sources:
            raise OmniBrainValidationError("resolution_requires_source_ids")
        if len(sources) != len(set(sources)):
            raise OmniBrainValidationError("resolution_source_ids_must_be_unique")
        original = forecasts[0]
        resolution_time = _utc(recorded_at_utc)
        forecast_time = _utc(original.recorded_at_utc)
        if resolution_time < forecast_time:
            raise OmniBrainValidationError("resolution_cannot_precede_forecast")
        forecast_sources = set(original.payload.get("source_ids", []))
        if forecast_sources.intersection(sources):
            raise OmniBrainValidationError("resolution_sources_must_be_independent_of_forecast_sources")
        try:
            return self.journal.append(
                event_id=f"omnibrain-resolution:{forecast_id}",
                event_type="omnibrain_forecast_resolution", subject_id=original.subject_id,
                actor_ref=_required_text(actor_ref, "actor_ref"),
                recorded_at_utc=resolution_time,
                idempotency_key=f"omnibrain-resolution:{forecast_id}",
                payload={"forecast_id": forecast_id, "outcome": outcome,
                         "resolution_source_ids": list(sources),
                         "resolution_note": _required_text(resolution_note, "resolution_note", 300),
                         "forecast_probability": original.payload["probability"],
                         "baseline_probability": original.payload["baseline_probability"],
                         "forecast_event_hash": original.event_hash},
            )
        except (sqlite3.IntegrityError, IdempotencyConflict) as exc:
            raise OmniBrainValidationError("forecast_already_resolved_or_conflicting_retry") from exc

    def forecast_metrics(self) -> dict[str, Any]:
        # Use the paginated reader: a fixed first-page read silently undercounts
        # forecasts once the append-only journal grows beyond 1,000 events.
        events = self._all_events()
        forecasts = {e.payload["forecast_id"]: e for e in events if e.event_type == "omnibrain_forecast"}
        resolutions = {e.payload["forecast_id"]: e for e in events if e.event_type == "omnibrain_forecast_resolution"}
        resolved = [(forecasts[k], resolutions[k]) for k in forecasts.keys() & resolutions.keys()]
        if not resolved:
            return {"forecast_count": len(forecasts), "resolved_count": 0,
                    "brier": None, "benchmark_brier": None,
                    "flags": ["no_resolved_forecasts"], "sample_sufficient": False}
        probs = [f.payload["probability"] for f, _ in resolved]
        base = [f.payload["baseline_probability"] for f, _ in resolved]
        outcomes = [r.payload["outcome"] for _, r in resolved]
        brier = sum((p-y)**2 for p, y in zip(probs, outcomes)) / len(outcomes)
        benchmark = sum((p-y)**2 for p, y in zip(base, outcomes)) / len(outcomes)
        flags = list(forecast_review_metrics(
            forecast_count=len(forecasts), resolved_count=len(resolved),
            brier=brier, benchmark_brier=benchmark,
        ))
        return {"forecast_count": len(forecasts), "resolved_count": len(resolved),
                "brier": brier, "benchmark_brier": benchmark,
                "flags": flags, "sample_sufficient": len(resolved) >= 30}

    def dashboard_summary(self) -> dict[str, Any]:
        # Dashboard totals must cover the complete journal, not only page one.
        events = self._all_events()
        runs = [e for e in events if e.event_type == "omnibrain_run"]
        outputs = [e for e in events if e.event_type == "omnibrain_desk_output"]
        status_events = [e for e in events if e.event_type == "omnibrain_task_status"]
        latest_status = {}
        for event in status_events:
            latest_status[(event.payload["run_id"], event.payload["desk_id"])] = event.payload["status"]
        task_counts = {"PENDING": 0, "IN_PROGRESS": 0, "BLOCKED": 0, "COMPLETED": 0}
        for plan in runs:
            for assignment in plan.payload.get("desk_assignments", []):
                key = (plan.payload["run_id"], assignment["desk_id"])
                state = latest_status.get(key, "PENDING")
                task_counts[state] = task_counts.get(state, 0) + 1
        return {
            "registry": {"desk_count": len(COMMAND_DESKS), "desk_ids": [d.desk_id for d in COMMAND_DESKS]},
            "run_count": len(runs), "desk_output_count": len(outputs),
            "task_counts": task_counts,
            "forecast_metrics": self.forecast_metrics(),
            "journal_chain_valid": self.journal.verify(),
            "agents_deployed": False, "market_data_connected": False,
            "live_trading": False, "execution_allowed": False,
        }


def review_run(*, envelope: EvidenceEnvelope, independent_review_complete: bool,
               risk_veto: bool = False, critical_findings_open: bool = False,
               unresolved_conflict: bool = False,
               strategy_validation_required: bool = False,
               out_of_sample_pass: bool = False,
               cost_model_complete: bool = False) -> tuple[ReviewDisposition, tuple[str, ...]]:
    envelope = EvidenceEnvelope.from_mapping(envelope.to_dict())
    assessment = ReviewAssessment(
        source_ids=envelope.source_ids, evidence_ids=envelope.evidence_ids,
        dataset_hash=envelope.dataset_hash, as_of_utc=envelope.as_of_utc,
        quality_status=envelope.quality_status,
        independent_review_complete=independent_review_complete,
        risk_veto=risk_veto, critical_findings_open=critical_findings_open,
        unresolved_conflict=unresolved_conflict,
        strategy_validation_required=strategy_validation_required,
        out_of_sample_pass=out_of_sample_pass,
        cost_model_complete=cost_model_complete,
    )
    disposition, flags = evaluate_review(assessment)
    if not envelope.fact_interpretation_separated and disposition == ReviewDisposition.READY_FOR_HUMAN_REVIEW:
        return ReviewDisposition.INSUFFICIENT_EVIDENCE, ("fact_interpretation_not_separated",)
    if len(envelope.source_ids) < 2 and disposition == ReviewDisposition.READY_FOR_HUMAN_REVIEW:
        return ReviewDisposition.INSUFFICIENT_EVIDENCE, ("independent_source_count_below_two",)
    return disposition, flags

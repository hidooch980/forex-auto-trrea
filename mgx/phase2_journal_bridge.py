"""Typed bridge from Phase 2 immutable result objects to the Phase 3 journal.

This is an explicit persistence adapter: callers invoke it after a Phase 2
service has produced a result. It never runs services, approves decisions,
connects providers, or executes orders.
"""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from enum import Enum
import json
from typing import Any

from mgx.phase3_runtime import Phase3Journal, Phase3StoreError, StoredEvent


PHASE2_SERVICE_TYPES = {
    "asset_lifecycle": "asset_transition",
    "portfolio_exposure": "portfolio_snapshot",
    "stress_testing": "stress_test",
    "execution_cost": "execution_cost_estimate",
    "model_risk": "model_risk_transition",
    "research_library": "research_artifact",
}


def _to_json_value(value: Any) -> Any:
    """Convert supported immutable service result values to strict JSON data."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return _to_json_value(asdict(value))
    if isinstance(value, dict):
        return {str(key): _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_json_value(item) for item in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise Phase3StoreError(f"unsupported Phase 2 result value: {type(value).__name__}")


def record_phase2_result(
    journal: Phase3Journal,
    *,
    service: str,
    event_id: str,
    subject_id: str,
    actor_ref: str,
    recorded_at_utc: str,
    idempotency_key: str,
    result: Any,
) -> StoredEvent:
    """Persist one actual Phase 2 result object with stable service identity.

    Dataclass results are serialized recursively, including Enum values and
    tuples. Non-finite floats and unsupported objects are rejected by the
    journal's canonical JSON validator. The caller supplies stable IDs and
    attribution; actor_ref remains attribution, never authenticated approval.
    """
    if service not in PHASE2_SERVICE_TYPES:
        raise Phase3StoreError("unknown Phase 2 service")
    if not is_dataclass(result) or isinstance(result, type):
        raise Phase3StoreError("Phase 2 result must be a dataclass service result")
    payload = _to_json_value(result)
    if not isinstance(payload, dict) or not payload:
        raise Phase3StoreError("Phase 2 result must serialize to a non-empty object")
    # Validate strict JSON before crossing the persistence boundary.
    try:
        json.dumps(payload, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise Phase3StoreError("Phase 2 result is not finite JSON data") from exc
    return journal.record_service_output(
        service=service,
        event_id=event_id,
        subject_id=subject_id,
        actor_ref=actor_ref,
        recorded_at_utc=recorded_at_utc,
        idempotency_key=idempotency_key,
        result=payload,
    )

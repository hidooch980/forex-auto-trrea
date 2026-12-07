"""Fail-closed operational readiness assessment for MGX.

This module records evidence supplied by an operator; it does not probe providers,
authenticate accounts, verify signatures, or grant production/execution authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable


REQUIRED_OPERATIONAL_GATES = (
    "live_market_data_provider",
    "persistent_data_scheduler",
    "broker_account_snapshot",
    "identity_and_mfa",
    "external_backup_and_hash_anchor",
    "mt5_compile_and_terminal_test",
    "market_backtest_and_fill_simulation",
    "operational_control_center",
)


class ReadinessEvidenceError(ValueError):
    """Raised when readiness evidence is malformed or ambiguous."""


@dataclass(frozen=True)
class OperationalGateEvidence:
    gate: str
    verified: bool
    evidence_ref: str
    verified_at_utc: str
    expires_at_utc: str | None = None

    def validate(self, as_of_utc: datetime) -> tuple[str, ...]:
        reasons: list[str] = []
        if self.gate not in REQUIRED_OPERATIONAL_GATES:
            reasons.append("unknown_gate")
        if not isinstance(self.verified, bool):
            reasons.append("verified_flag_invalid")
        if not isinstance(self.evidence_ref, str) or not self.evidence_ref.strip():
            reasons.append("evidence_reference_missing")
        verified_at = _parse_utc(self.verified_at_utc)
        if verified_at is None:
            reasons.append("verified_at_invalid")
        elif verified_at > as_of_utc:
            reasons.append("evidence_from_future")
        if self.expires_at_utc is not None:
            expires_at = _parse_utc(self.expires_at_utc)
            if expires_at is None:
                reasons.append("expires_at_invalid")
            elif expires_at <= as_of_utc:
                reasons.append("evidence_expired")
            elif verified_at is not None and expires_at <= verified_at:
                reasons.append("expiry_not_after_verification")
        if not self.verified:
            reasons.append("gate_not_verified")
        return tuple(reasons)


@dataclass(frozen=True)
class ProductionReadinessAssessment:
    status: str
    required_gates: tuple[str, ...]
    satisfied_gates: tuple[str, ...]
    missing_gates: tuple[str, ...]
    invalid_evidence: tuple[tuple[str, tuple[str, ...]], ...]
    human_signoff_required: bool = True
    production_authorized: bool = False
    execution_allowed: bool = False


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def assess_production_readiness(
    evidence: Iterable[OperationalGateEvidence],
    *,
    as_of_utc: str,
) -> ProductionReadinessAssessment:
    """Assess explicit evidence without ever granting production authority."""
    cutoff = _parse_utc(as_of_utc)
    if cutoff is None:
        raise ReadinessEvidenceError("as_of_utc_must_be_timezone_aware")

    try:
        rows = tuple(evidence)
    except TypeError as exc:
        raise ReadinessEvidenceError("evidence_must_be_iterable") from exc
    if any(not isinstance(row, OperationalGateEvidence) for row in rows):
        raise ReadinessEvidenceError("evidence_rows_must_be_typed")

    gates = [row.gate for row in rows]
    # Validate names before set/dict operations: malformed list/dict values
    # must produce a stable domain error, never an incidental TypeError.
    if any(not isinstance(gate, str) or not gate.strip() for gate in gates):
        raise ReadinessEvidenceError("gate_name_must_be_nonempty_string")
    if len(gates) != len(set(gates)):
        raise ReadinessEvidenceError("duplicate_gate_evidence")

    by_gate = {row.gate: row for row in rows}
    missing = tuple(gate for gate in REQUIRED_OPERATIONAL_GATES if gate not in by_gate)
    # Unknown evidence is a hard blocker. Previously it was silently ignored
    # because the validation loop only visited the required gate names.
    invalid: list[tuple[str, tuple[str, ...]]] = [
        (gate, ("unknown_gate",))
        for gate in gates
        if gate not in REQUIRED_OPERATIONAL_GATES
    ]
    satisfied: list[str] = []
    for gate in REQUIRED_OPERATIONAL_GATES:
        row = by_gate.get(gate)
        if row is None:
            continue
        reasons = row.validate(cutoff)
        if reasons:
            invalid.append((gate, reasons))
        else:
            satisfied.append(gate)

    complete = not missing and not invalid and len(satisfied) == len(REQUIRED_OPERATIONAL_GATES)
    return ProductionReadinessAssessment(
        status="READY_FOR_INDEPENDENT_REVIEW" if complete else "PRODUCTION_BLOCKED",
        required_gates=REQUIRED_OPERATIONAL_GATES,
        satisfied_gates=tuple(satisfied),
        missing_gates=missing,
        invalid_evidence=tuple(invalid),
    )

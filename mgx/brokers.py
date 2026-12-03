"""Provider-neutral broker due-diligence scoring for MGX.

This module evaluates supplied evidence only. It performs no network lookups,
does not name or rank real brokers without verified records, and cannot
connect an account or authorize trading.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from urllib.parse import urlparse
from typing import Iterable


class EvidenceKind(str, Enum):
    REGULATOR_REGISTER = "regulator_register"
    REGULATOR_WARNING = "regulator_warning"
    LEGAL_DOCUMENT = "legal_document"
    CLIENT_AGREEMENT = "client_agreement"
    FEE_SCHEDULE = "fee_schedule"
    EXECUTION_REPORT = "execution_report"
    PLATFORM_DOCUMENTATION = "platform_documentation"
    AUDITED_FINANCIALS = "audited_financials"
    INDEPENDENT_TEST = "independent_test"
    USER_REPORT = "user_report"


class Finding(str, Enum):
    VERIFIED_PASS = "verified_pass"
    VERIFIED_FAIL = "verified_fail"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    kind: EvidenceKind
    title: str
    url: str
    checked_at_utc: str
    published_at_utc: str | None = None
    content_sha256: str | None = None


@dataclass(frozen=True)
class Criterion:
    criterion_id: str
    finding: Finding
    evidence_ids: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class BrokerDossier:
    broker_id: str
    brand_name: str
    legal_entity: str
    client_jurisdiction: str
    regulator: str
    license_number: str
    assessed_at_utc: str
    evidence: tuple[Evidence, ...]
    criteria: tuple[Criterion, ...]


@dataclass(frozen=True)
class BrokerAssessment:
    broker_id: str
    score: float | None
    evidence_coverage_percent: float
    verified_pass_weight: float
    verified_fail_weight: float
    status: str
    hard_stops: tuple[str, ...]
    unknown_criteria: tuple[str, ...]
    findings: tuple[tuple[str, str, float], ...]
    assessed_at_utc: str


# Weights are a research rubric, not a regulator or a guarantee of safety.
CRITERIA_WEIGHTS: dict[str, float] = {
    "license_entity_match": 20.0,
    "client_funds_protection": 12.0,
    "withdrawal_reliability": 12.0,
    "negative_balance_protection": 7.0,
    "execution_quality": 12.0,
    "total_cost_transparency": 9.0,
    "instrument_contract_quality": 8.0,
    "mt5_platform_compatibility": 7.0,
    "complaints_and_enforcement": 7.0,
    "support_and_dispute_process": 6.0,
}
HARD_STOP_CRITERIA = {
    "license_entity_match",
    "withdrawal_reliability",
    "complaints_and_enforcement",
}
MIN_EVIDENCE_COVERAGE = 70.0
MAX_EVIDENCE_AGE_DAYS = 365
REQUIRED_EVIDENCE_KINDS: dict[str, set[EvidenceKind]] = {
    "license_entity_match": {EvidenceKind.REGULATOR_REGISTER, EvidenceKind.REGULATOR_WARNING},
    "client_funds_protection": {EvidenceKind.REGULATOR_REGISTER, EvidenceKind.LEGAL_DOCUMENT, EvidenceKind.CLIENT_AGREEMENT, EvidenceKind.AUDITED_FINANCIALS},
    "withdrawal_reliability": {EvidenceKind.LEGAL_DOCUMENT, EvidenceKind.CLIENT_AGREEMENT, EvidenceKind.INDEPENDENT_TEST, EvidenceKind.AUDITED_FINANCIALS},
    "negative_balance_protection": {EvidenceKind.LEGAL_DOCUMENT, EvidenceKind.CLIENT_AGREEMENT, EvidenceKind.REGULATOR_REGISTER},
    "execution_quality": {EvidenceKind.EXECUTION_REPORT, EvidenceKind.INDEPENDENT_TEST},
    "total_cost_transparency": {EvidenceKind.FEE_SCHEDULE, EvidenceKind.CLIENT_AGREEMENT},
    "instrument_contract_quality": {EvidenceKind.LEGAL_DOCUMENT, EvidenceKind.CLIENT_AGREEMENT, EvidenceKind.PLATFORM_DOCUMENTATION},
    "mt5_platform_compatibility": {EvidenceKind.PLATFORM_DOCUMENTATION, EvidenceKind.INDEPENDENT_TEST},
    "complaints_and_enforcement": {EvidenceKind.REGULATOR_WARNING, EvidenceKind.REGULATOR_REGISTER, EvidenceKind.INDEPENDENT_TEST},
    "support_and_dispute_process": {EvidenceKind.LEGAL_DOCUMENT, EvidenceKind.CLIENT_AGREEMENT, EvidenceKind.INDEPENDENT_TEST},
}


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp is required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be ISO-8601 UTC") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("timestamp must include UTC timezone")
    return parsed.astimezone(timezone.utc)


def _valid_https_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return parsed.scheme == "https" and bool(parsed.netloc)
    except (TypeError, ValueError):
        return False


def assess_broker(dossier: BrokerDossier, *, now_utc: str | None = None) -> BrokerAssessment:
    """Score only explicit, evidence-backed findings; missing evidence is unknown."""
    required_identity = (
        dossier.broker_id, dossier.brand_name, dossier.legal_entity,
        dossier.client_jurisdiction, dossier.regulator, dossier.license_number,
    )
    if not all(isinstance(value, str) and value.strip() for value in required_identity):
        raise ValueError("broker and regulated-entity identity fields are mandatory")

    assessed_at = _utc(dossier.assessed_at_utc)
    now = _utc(now_utc) if now_utc else datetime.now(timezone.utc)
    if assessed_at > now:
        raise ValueError("assessment timestamp cannot be in the future")

    evidence_by_id: dict[str, Evidence] = {}
    for item in dossier.evidence:
        if not item.evidence_id or item.evidence_id in evidence_by_id:
            raise ValueError("evidence IDs must be non-empty and unique")
        if not item.title.strip() or not _valid_https_url(item.url):
            raise ValueError(f"evidence {item.evidence_id} requires title and HTTPS URL")
        checked = _utc(item.checked_at_utc)
        if checked > now:
            raise ValueError(f"evidence {item.evidence_id} checked in the future")
        if item.published_at_utc:
            published = _utc(item.published_at_utc)
            if published > now:
                raise ValueError(f"evidence {item.evidence_id} publication is in the future")
        evidence_by_id[item.evidence_id] = item

    criteria_by_id: dict[str, Criterion] = {}
    for item in dossier.criteria:
        if item.criterion_id not in CRITERIA_WEIGHTS:
            raise ValueError(f"unknown criterion: {item.criterion_id}")
        if item.criterion_id in criteria_by_id:
            raise ValueError(f"duplicate criterion: {item.criterion_id}")
        if not isinstance(item.finding, Finding):
            raise ValueError(f"invalid finding for {item.criterion_id}")
        for evidence_id in item.evidence_ids:
            if evidence_id not in evidence_by_id:
                raise ValueError(f"missing evidence reference: {evidence_id}")
        if item.finding in (Finding.VERIFIED_PASS, Finding.VERIFIED_FAIL):
            if not item.evidence_ids:
                raise ValueError(f"verified finding requires evidence: {item.criterion_id}")
            allowed_kinds = REQUIRED_EVIDENCE_KINDS[item.criterion_id]
            if not any(evidence_by_id[e].kind in allowed_kinds for e in item.evidence_ids):
                raise ValueError(f"evidence source type is not sufficient for {item.criterion_id}")
        criteria_by_id[item.criterion_id] = item

    passed = failed = covered = 0.0
    hard_stops: list[str] = []
    unknown: list[str] = []
    findings: list[tuple[str, str, float]] = []
    for criterion_id, weight in CRITERIA_WEIGHTS.items():
        criterion = criteria_by_id.get(criterion_id)
        finding = criterion.finding if criterion else Finding.UNKNOWN
        # Evidence older than the allowed window cannot support a current pass/fail.
        if finding in (Finding.VERIFIED_PASS, Finding.VERIFIED_FAIL):
            latest_check = max(_utc(evidence_by_id[e].checked_at_utc) for e in criterion.evidence_ids)
            if (now - latest_check).days > MAX_EVIDENCE_AGE_DAYS:
                finding = Finding.UNKNOWN
        findings.append((criterion_id, finding.value, weight))
        if finding == Finding.VERIFIED_PASS:
            passed += weight
            covered += weight
        elif finding == Finding.VERIFIED_FAIL:
            failed += weight
            covered += weight
            if criterion_id in HARD_STOP_CRITERIA:
                hard_stops.append(criterion_id)
        else:
            unknown.append(criterion_id)

    coverage = covered
    score = (passed / covered * 100.0) if covered else None
    if hard_stops:
        status = "BLOCKED_HARD_STOP"
    elif coverage < MIN_EVIDENCE_COVERAGE:
        status = "INSUFFICIENT_EVIDENCE"
    elif failed > 0:
        status = "CONDITIONAL_REVIEW_REQUIRED"
    else:
        status = "RESEARCH_ONLY_CANDIDATE"

    return BrokerAssessment(
        broker_id=dossier.broker_id,
        score=round(score, 2) if score is not None else None,
        evidence_coverage_percent=round(coverage, 2),
        verified_pass_weight=passed,
        verified_fail_weight=failed,
        status=status,
        hard_stops=tuple(hard_stops),
        unknown_criteria=tuple(unknown),
        findings=tuple(findings),
        assessed_at_utc=assessed_at.isoformat().replace("+00:00", "Z"),
    )


def build_mt5_handoff(
    dossier: BrokerDossier,
    assessment: BrokerAssessment,
    *,
    demo_test_passed: bool = False,
    owner_approved: bool = False,
) -> dict:
    """Produce a disabled integration contract; never returns enabled=True."""
    if dossier.broker_id != assessment.broker_id:
        raise ValueError("dossier and assessment broker IDs do not match")
    return {
        "schema_version": "1.0",
        "broker_id": dossier.broker_id,
        "brand_name": dossier.brand_name,
        "legal_entity": dossier.legal_entity,
        "client_jurisdiction": dossier.client_jurisdiction,
        "regulator": dossier.regulator,
        "license_number": dossier.license_number,
        "due_diligence_status": assessment.status,
        "due_diligence_score": assessment.score,
        "evidence_coverage_percent": assessment.evidence_coverage_percent,
        "assessment_timestamp_utc": assessment.assessed_at_utc,
        "demo_test_passed": bool(demo_test_passed),
        "owner_approved": bool(owner_approved),
        "enabled": False,
        "execution_permissions": {
            "read_account": False,
            "read_positions": False,
            "place_orders": False,
            "modify_orders": False,
            "close_positions": False,
        },
        "instrument_specs": [],
        "required_future_checks": [
            "verify exact regulated entity and client jurisdiction",
            "verify broker server and account type in the user's own MT5 terminal",
            "cross-check live symbol contract metadata against reviewed instrument_specs",
            "demo-test spread, commission, swap, slippage, rejects and partial fills",
            "verify withdrawal and client-money terms with current primary sources",
            "obtain explicit action-scoped owner approval before any account connection",
        ],
        "no_credentials_or_account_secrets": True,
    }

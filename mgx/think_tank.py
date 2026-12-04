"""MGX Central Brain: deterministic research synthesis and governance contracts.

This module coordinates evidence packets; it does not instantiate AI agents,
fetch data, predict profit, approve capital deployment, or execute orders.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from mgx.departments import DEPARTMENTS
from mgx.market_halls import HALLS


class Stance(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    NO_VIEW = "NO_VIEW"


class DossierStatus(str, Enum):
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTED_NO_TRADE = "CONFLICTED_NO_TRADE"
    BLOCKED_BY_RISK_OR_AUDIT = "BLOCKED_BY_RISK_OR_AUDIT"


@dataclass(frozen=True)
class ThoughtRole:
    role_id: str
    title: str
    mandate: str
    independence_group: str


THOUGHT_ROLES = (
    ThoughtRole("T01","Chief Market Strategist","Integrate market context without overriding source evidence.","strategy"),
    ThoughtRole("T02","Macro Economist","Assess policy, rates, inflation and macro transmission.","macro"),
    ThoughtRole("T03","Market Microstructure Expert","Assess spread, liquidity, execution and venue mechanics.","microstructure"),
    ThoughtRole("T04","Price Action Researcher","Assess confirmed structure, OB, trendlines and supply/demand candidates.","price_action"),
    ThoughtRole("T05","Quantitative Scientist","Test statistical validity, uncertainty and robustness.","quant"),
    ThoughtRole("T06","Risk Scientist","Assess exposure, tail risk, leverage and stress.","risk"),
    ThoughtRole("T07","News Verification Editor","Separate verified facts, interpretation, rumor and forecasts.","intelligence"),
    ThoughtRole("T08","Broker Due-Diligence Specialist","Assess legal entity, regulator evidence and execution history.","broker"),
    ThoughtRole("T09","Crypto Protocol Analyst","Assess chain, contract, protocol and token-specific risks.","digital_assets"),
    ThoughtRole("T10","Cross-Asset Correlation Analyst","Assess dependency, concentration and contagion.","cross_asset"),
    ThoughtRole("T11","Strategy Validation Scientist","Audit backtests, holdouts, costs and leakage.","validation"),
    ThoughtRole("T12","Behavioral Bias Auditor","Detect anchoring, confirmation and hindsight bias.","adversarial"),
    ThoughtRole("T13","Data Provenance Auditor","Verify source, timestamp, dataset and quality lineage.","data_audit"),
    ThoughtRole("T14","Red-Team Critic","Attempt to falsify the thesis and identify failure modes.","adversarial"),
    ThoughtRole("T15","Independent Risk Veto Officer","Block unsafe or policy-violating proposals independently.","independent_control"),
    ThoughtRole("T16","Chief Synthesis Judge","Summarize evidence, conflicts and unresolved uncertainty; cannot waive veto.","synthesis"),
)


@dataclass(frozen=True)
class EvidencePacket:
    packet_id: str
    department_id: str
    specialist_role_id: str
    stance: Stance
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    dataset_id: str
    as_of_utc: str
    quality_status: str
    limitations: tuple[str, ...] = ()
    hard_risk_flag: bool = False
    independent_veto: bool = False


@dataclass(frozen=True)
class CentralDossier:
    dossier_id: str
    instrument_id: str
    hall_id: str
    as_of_utc: str
    status: DossierStatus
    disposition: str
    packet_count: int
    departments_covered: tuple[str, ...]
    stances: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    unresolved_limitations: tuple[str, ...]
    governance_flags: tuple[str, ...]


def validate_thought_roles(roles: Iterable[ThoughtRole] = THOUGHT_ROLES):
    roles = tuple(roles)
    ids = [r.role_id for r in roles]
    errors = []
    if len(ids) != len(set(ids)):
        errors.append("duplicate_thought_role_id")
    if len(roles) < 12:
        errors.append("insufficient_thought_role_coverage")
    if not any(r.independence_group == "adversarial" for r in roles):
        errors.append("missing_adversarial_role")
    if not any(r.independence_group == "independent_control" for r in roles):
        errors.append("missing_independent_veto_role")
    if not any(r.independence_group == "synthesis" for r in roles):
        errors.append("missing_synthesis_role")
    return tuple(errors)


def synthesize_dossier(*, dossier_id: str, instrument_id: str, hall_id: str,
                       as_of_utc: str, packets: Iterable[EvidencePacket],
                       required_departments: tuple[str, ...] = (),
                       minimum_evidence_packets: int = 3) -> CentralDossier:
    """Combine reports without majority voting; fail closed on missing evidence."""
    rows = tuple(packets)
    known_depts = {d.department_id for d in DEPARTMENTS}
    known_halls = {h.hall_id for h in HALLS}
    flags = []
    if not dossier_id or not instrument_id or not as_of_utc:
        flags.append("missing_dossier_identity_or_asof")
    if hall_id not in known_halls:
        flags.append("unknown_market_hall")
    if not rows:
        flags.append("no_research_packets")
    for p in rows:
        if p.department_id not in known_depts:
            flags.append(f"unknown_department:{p.department_id}")
        if not p.packet_id or not p.dataset_id or not p.as_of_utc:
            flags.append(f"incomplete_packet:{p.packet_id or 'unknown'}")
        if not p.source_ids or not p.evidence_ids:
            flags.append(f"missing_source_or_evidence:{p.packet_id or 'unknown'}")
        if p.quality_status != "PASS":
            flags.append(f"data_quality_not_pass:{p.packet_id or 'unknown'}")
    if any(p.independent_veto for p in rows):
        flags.append("independent_veto")
    if any(p.hard_risk_flag for p in rows):
        flags.append("hard_risk_flag")
    covered = tuple(sorted({p.department_id for p in rows if p.department_id in known_depts}))
    missing = sorted(set(required_departments) - set(covered))
    if missing:
        flags.extend(f"required_department_missing:{d}" for d in missing)
    evidence = tuple(sorted({e for p in rows for e in p.evidence_ids}))
    sources = tuple(sorted({s for p in rows for s in p.source_ids}))
    limitations = tuple(sorted({x for p in rows for x in p.limitations}))
    stances = tuple(sorted({p.stance.value for p in rows if p.stance != Stance.NO_VIEW}))
    if "independent_veto" in flags or "hard_risk_flag" in flags:
        status, disposition = DossierStatus.BLOCKED_BY_RISK_OR_AUDIT, "STOP_AND_ESCALATE"
    elif flags or len(rows) < minimum_evidence_packets or len(evidence) == 0:
        status, disposition = DossierStatus.INSUFFICIENT_EVIDENCE, "INSUFFICIENT_EVIDENCE"
    elif Stance.BULLISH.value in stances and Stance.BEARISH.value in stances:
        status, disposition = DossierStatus.CONFLICTED_NO_TRADE, "NO_TRADE_PENDING_RESOLUTION"
    else:
        status, disposition = DossierStatus.READY_FOR_HUMAN_REVIEW, "RESEARCH_ONLY_HUMAN_REVIEW"
    return CentralDossier(
        dossier_id=dossier_id, instrument_id=instrument_id, hall_id=hall_id,
        as_of_utc=as_of_utc, status=status, disposition=disposition,
        packet_count=len(rows), departments_covered=covered, stances=stances,
        evidence_ids=evidence, source_ids=sources,
        unresolved_limitations=limitations, governance_flags=tuple(sorted(set(flags))),
    )

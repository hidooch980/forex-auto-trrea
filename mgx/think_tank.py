"""MGX Central Brain: deterministic research synthesis and governance contracts.

This module coordinates evidence packets; it does not instantiate AI agents,
fetch data, predict profit, approve capital deployment, or execute orders.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Iterable

from mgx.departments import DEPARTMENTS
from mgx.market_halls import HALLS


def _is_utc_timestamp(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None and parsed.utcoffset().total_seconds() == 0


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
class EvidenceLineage:
    """Immutable packet-to-source lineage retained in the central dossier."""
    packet_id: str
    department_id: str
    specialist_role_id: str
    dataset_id: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    quality_status: str
    as_of_utc: str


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
    dataset_ids: tuple[str, ...]
    packet_lineage: tuple[EvidenceLineage, ...]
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
    try:
        supplied_rows = tuple(packets)
    except TypeError:
        supplied_rows = ()
        invalid_packet_collection = True
    else:
        invalid_packet_collection = False
    known_depts = {d.department_id for d in DEPARTMENTS}
    known_halls = {h.hall_id for h in HALLS}
    known_roles = {role.role_id for role in THOUGHT_ROLES}
    flags = []
    rows = []
    packet_ids = set()
    invalid_governance_flags = False
    if invalid_packet_collection:
        flags.append("research_packets_must_be_iterable")
    if not all(isinstance(value, str) and value.strip()
               for value in (dossier_id, instrument_id, hall_id, as_of_utc)):
        flags.append("missing_dossier_identity_or_asof")
    if not _is_utc_timestamp(as_of_utc):
        flags.append("invalid_dossier_asof_utc")
    if not isinstance(hall_id, str) or hall_id not in known_halls:
        flags.append("unknown_market_hall")
    if not isinstance(minimum_evidence_packets, int) or isinstance(minimum_evidence_packets, bool) or minimum_evidence_packets < 1:
        flags.append("minimum_evidence_packets_invalid")
    if not supplied_rows:
        flags.append("no_research_packets")
    for p in supplied_rows:
        if not isinstance(p, EvidencePacket):
            flags.append("invalid_evidence_packet_type")
            continue
        packet_id = p.packet_id if isinstance(p.packet_id, str) else "unknown"
        required_text = (p.packet_id, p.department_id, p.specialist_role_id,
                         p.dataset_id, p.as_of_utc, p.quality_status)
        if any(not isinstance(value, str) or not value.strip() for value in required_text):
            flags.append(f"incomplete_packet:{packet_id}")
        if isinstance(p.packet_id, str):
            if p.packet_id in packet_ids:
                flags.append(f"duplicate_packet_id:{p.packet_id}")
            packet_ids.add(p.packet_id)
        if not isinstance(p.department_id, str) or p.department_id not in known_depts:
            flags.append(f"unknown_department:{p.department_id}")
        if not isinstance(p.specialist_role_id, str) or p.specialist_role_id not in known_roles:
            flags.append(f"unknown_specialist_role:{p.specialist_role_id}")
        if not _is_utc_timestamp(p.as_of_utc):
            flags.append(f"invalid_packet_asof_utc:{packet_id}")
        if p.as_of_utc != as_of_utc:
            flags.append(f"packet_asof_mismatch:{packet_id}")
        if not isinstance(p.stance, Stance):
            flags.append(f"invalid_packet_stance:{packet_id}")
        if (not isinstance(p.source_ids, tuple) or not p.source_ids
                or any(not isinstance(value, str) or not value.strip() for value in p.source_ids)
                or len(p.source_ids) != len(set(p.source_ids))):
            flags.append(f"missing_or_invalid_sources:{packet_id}")
        if (not isinstance(p.evidence_ids, tuple) or not p.evidence_ids
                or any(not isinstance(value, str) or not value.strip() for value in p.evidence_ids)
                or len(p.evidence_ids) != len(set(p.evidence_ids))):
            flags.append(f"missing_or_invalid_evidence:{packet_id}")
        if not isinstance(p.limitations, tuple) or any(
            not isinstance(value, str) or not value.strip() for value in p.limitations
        ):
            flags.append(f"invalid_packet_limitations:{packet_id}")
        if p.quality_status != "PASS":
            flags.append(f"data_quality_not_pass:{packet_id}")
        if type(p.independent_veto) is not bool or type(p.hard_risk_flag) is not bool:
            invalid_governance_flags = True
            flags.append(f"invalid_governance_flag_type:{packet_id}")
        rows.append(p)
    rows = tuple(rows)
    if any(p.independent_veto is True for p in rows):
        flags.append("independent_veto")
    if any(p.hard_risk_flag is True for p in rows):
        flags.append("hard_risk_flag")
    if invalid_governance_flags:
        flags.append("invalid_governance_flag_type")
    covered = tuple(sorted({
        p.department_id for p in rows
        if isinstance(p.department_id, str) and p.department_id in known_depts
    }))
    if (not isinstance(required_departments, tuple)
            or any(not isinstance(value, str) or not value.strip() for value in required_departments)
            or len(set(required_departments)) != len(required_departments)):
        flags.append("required_departments_invalid")
        required_departments = ()
    missing = sorted(set(required_departments) - set(covered))
    if missing:
        flags.extend(f"required_department_missing:{d}" for d in missing)
    # An evidence ID may legitimately be reused by multiple departments only
    # when it resolves to the same dataset and the same source lineage.
    # Otherwise global set-deduplication would conceal a provenance collision.
    evidence_lineage = {}
    for packet in rows:
        if (not isinstance(packet.evidence_ids, tuple)
                or not isinstance(packet.source_ids, tuple)
                or not isinstance(packet.dataset_id, str)
                or any(not isinstance(item, str) or not item.strip()
                       for item in packet.evidence_ids)
                or any(not isinstance(item, str) or not item.strip()
                       for item in packet.source_ids)):
            continue
        lineage = (packet.dataset_id, tuple(sorted(packet.source_ids)))
        for evidence_id in packet.evidence_ids:
            previous_lineage = evidence_lineage.get(evidence_id)
            if previous_lineage is not None and previous_lineage != lineage:
                flags.append(f"evidence_identity_collision:{evidence_id}")
            else:
                evidence_lineage[evidence_id] = lineage
    evidence = tuple(sorted({e for p in rows if isinstance(p.evidence_ids, tuple) for e in p.evidence_ids if isinstance(e, str)}))
    sources = tuple(sorted({s for p in rows if isinstance(p.source_ids, tuple) for s in p.source_ids if isinstance(s, str)}))
    datasets = tuple(sorted({p.dataset_id for p in rows if isinstance(p.dataset_id, str) and p.dataset_id.strip()}))
    lineage = tuple(sorted((
        EvidenceLineage(
            packet_id=p.packet_id, department_id=p.department_id,
            specialist_role_id=p.specialist_role_id, dataset_id=p.dataset_id,
            source_ids=p.source_ids, evidence_ids=p.evidence_ids,
            quality_status=p.quality_status, as_of_utc=p.as_of_utc,
        )
        for p in rows
        if all(isinstance(value, str) and value.strip() for value in (
            p.packet_id, p.department_id, p.specialist_role_id,
            p.dataset_id, p.quality_status, p.as_of_utc,
        ))
        and isinstance(p.source_ids, tuple)
        and all(isinstance(value, str) and value.strip() for value in p.source_ids)
        and isinstance(p.evidence_ids, tuple)
        and all(isinstance(value, str) and value.strip() for value in p.evidence_ids)
    ), key=lambda item: item.packet_id))
    limitations = tuple(sorted({x for p in rows if isinstance(p.limitations, tuple) for x in p.limitations if isinstance(x, str)}))
    stances = tuple(sorted({p.stance.value for p in rows if isinstance(p.stance, Stance) and p.stance != Stance.NO_VIEW}))
    if ("independent_veto" in flags or "hard_risk_flag" in flags
            or "invalid_governance_flag_type" in flags):
        status, disposition = DossierStatus.BLOCKED_BY_RISK_OR_AUDIT, "STOP_AND_ESCALATE"
    elif flags or len(rows) < (minimum_evidence_packets if isinstance(minimum_evidence_packets, int) and not isinstance(minimum_evidence_packets, bool) and minimum_evidence_packets > 0 else 1) or len(evidence) == 0:
        status, disposition = DossierStatus.INSUFFICIENT_EVIDENCE, "INSUFFICIENT_EVIDENCE"
    elif Stance.BULLISH.value in stances and Stance.BEARISH.value in stances:
        status, disposition = DossierStatus.CONFLICTED_NO_TRADE, "NO_TRADE_PENDING_RESOLUTION"
    else:
        status, disposition = DossierStatus.READY_FOR_HUMAN_REVIEW, "RESEARCH_ONLY_HUMAN_REVIEW"
    return CentralDossier(
        dossier_id=dossier_id, instrument_id=instrument_id, hall_id=hall_id,
        as_of_utc=as_of_utc, status=status, disposition=disposition,
        packet_count=len(rows), departments_covered=covered, stances=stances,
        evidence_ids=evidence, source_ids=sources, dataset_ids=datasets,
        packet_lineage=lineage, unresolved_limitations=limitations, governance_flags=tuple(sorted(set(flags))),
    )

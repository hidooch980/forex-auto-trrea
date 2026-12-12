"""Preserve disagreements instead of manufacturing specialist consensus."""
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Claim:
    specialist: str
    claim_id: str
    value: str
    evidence_ids: tuple[str, ...] = ()


def detect_conflicts(claims: Iterable[Claim]) -> tuple[dict, ...]:
    grouped: dict[str, list[Claim]] = {}
    for claim in claims:
        if not claim.claim_id.strip() or not claim.specialist.strip():
            raise ValueError("claim_id and specialist are required")
        grouped.setdefault(claim.claim_id, []).append(claim)
    results = []
    for claim_id in sorted(grouped):
        group = grouped[claim_id]
        values = {item.value.strip().casefold() for item in group}
        if len(values) > 1:
            results.append({
                "claim_id": claim_id,
                "status": "CONFLICTED",
                "claims": [
                    {"specialist": item.specialist, "value": item.value,
                     "evidence_ids": list(item.evidence_ids)}
                    for item in group
                ],
            })
    return tuple(results)

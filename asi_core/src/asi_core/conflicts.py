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
        if not isinstance(claim, Claim):
            raise TypeError("all claims must be Claim instances")
        for name in ("claim_id", "specialist", "value"):
            value = getattr(claim, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if not isinstance(claim.evidence_ids, tuple):
            raise TypeError("evidence_ids must be an immutable tuple")
        if any(not isinstance(value, str) or not value.strip() for value in claim.evidence_ids):
            raise ValueError("evidence references must be non-empty strings")
        if len(set(claim.evidence_ids)) != len(claim.evidence_ids):
            raise ValueError("duplicate evidence references")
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

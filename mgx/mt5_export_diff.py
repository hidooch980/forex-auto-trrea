"""Offline comparison of two independently archived MT5 normalized exports."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from mgx.mt5_financial_reconcile import BROKER_FIELDS, _read_broker_export
from mgx.mt5_normalization_evidence import (
    NormalizationEvidenceError, verify_normalized_mt5_export,
)


def compare_deal_record_sets(
    earlier: dict[str, dict[str, str]],
    later: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Describe ticket additions/removals/field changes without inferring their cause."""
    earlier_ids, later_ids = set(earlier), set(later)
    added = sorted(later_ids - earlier_ids, key=int)
    removed = sorted(earlier_ids - later_ids, key=int)
    changed = []
    unchanged = 0
    for ticket in sorted(earlier_ids & later_ids, key=int):
        fields = [field for field in BROKER_FIELDS if earlier[ticket][field] != later[ticket][field]]
        if fields:
            changed.append({"deal": ticket, "fields": fields})
        else:
            unchanged += 1
    return {
        "status": "IDENTICAL_DEAL_SETS" if not added and not removed and not changed
                  else "DEAL_SET_DIFFERENCES_FOUND",
        "earlier_deals": len(earlier),
        "later_deals": len(later),
        "unchanged_deals": unchanged,
        "added_in_later": added,
        "removed_from_later": removed,
        "changed_deals": changed,
        "completeness": "NOT_VERIFIED",
        "difference_cause": "NOT_INFERRED",
    }


def compare_archived_mt5_exports(
    evidence_root: str | Path,
    earlier_manifest_path: str | Path,
    later_manifest_path: str | Path,
) -> dict[str, Any]:
    """Verify both archived evidence packages and compare their normalized deal rows."""
    try:
        earlier_evidence = verify_normalized_mt5_export(evidence_root, earlier_manifest_path)
        later_evidence = verify_normalized_mt5_export(evidence_root, later_manifest_path)
    except NormalizationEvidenceError as exc:
        raise ValueError(f"normalization_evidence_invalid:{exc}") from exc
    earlier_scope, later_scope = earlier_evidence["scope"], later_evidence["scope"]
    if earlier_scope != later_scope:
        raise ValueError("normalized_export_scope_mismatch")
    earlier = _read_broker_export(
        earlier_evidence["normalized_export_path"],
        earlier_scope["account"], earlier_scope["server"], earlier_scope["currency"],
    )
    later = _read_broker_export(
        later_evidence["normalized_export_path"],
        later_scope["account"], later_scope["server"], later_scope["currency"],
    )
    comparison = compare_deal_record_sets(earlier, later)
    return {
        "schema": "mgx.mt5-independent-export-diff.v1",
        **comparison,
        "scope": {
            key: earlier_scope[key]
            for key in ("account", "server", "currency", "period_start", "period_end", "timezone")
        },
        "earlier_evidence": {
            "manifest_ref": str(earlier_manifest_path),
            "normalized_sha256": earlier_evidence["normalized_sha256"],
            "raw_sha256": earlier_evidence["raw_sha256"],
            "mapping_version": earlier_evidence["transformation"]["mapping_version"],
        },
        "later_evidence": {
            "manifest_ref": str(later_manifest_path),
            "normalized_sha256": later_evidence["normalized_sha256"],
            "raw_sha256": later_evidence["raw_sha256"],
            "mapping_version": later_evidence["transformation"]["mapping_version"],
        },
        "execution_allowed": False,
        "limitations": [
            "Added or removed deals describe differences between supplied exports, not proven broker omissions.",
            "Changed fields may reflect corrections, export differences, or source changes; cause is not inferred.",
            "Both packages must declare identical account, server, currency, period and timezone scope.",
            "Both normalized files are hash-verified against their manifests; publisher authenticity and export completeness remain unverified.",
        ],
    }

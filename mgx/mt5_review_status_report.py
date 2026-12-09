"""Read-only status report for MT5 export-difference human review."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mgx.mt5_review_decision_ledger import (
    DECISIONS, _canonical, _read, _sha256, _validate_dossier,
    verify_review_decision_events,
)

REPORT_SCHEMA = "mgx.mt5-export-review-status-report.v1"


class ReviewStatusReportError(ValueError):
    """Invalid review-status report input."""


def build_review_status_report(dossier: Any, ledger_path: str | Path) -> dict[str, Any]:
    dossier_hash, _ = _validate_dossier(dossier)
    # Verify and render the same in-memory snapshot to avoid a verify/read TOCTOU gap.
    events = _read(Path(ledger_path))
    verification = verify_review_decision_events(events, dossier)
    decisions = {event["item_id"]: event for event in events}
    rows = []
    counts = {decision: 0 for decision in sorted(DECISIONS)}
    pending = 0
    for item in dossier["review_items"]:
        event = decisions.get(item["item_id"])
        if event is None:
            pending += 1
            rows.append({
                "item_id": item["item_id"],
                "deal_ticket": item.get("deal_ticket"),
                "difference_type": item.get("difference_type"),
                "status": "PENDING_REVIEW",
                "decision": None,
                "reviewer_label": None,
                "decided_at_utc": None,
                "rationale": None,
                "evidence_refs": [],
            })
        else:
            counts[event["decision"]] += 1
            rows.append({
                "item_id": item["item_id"],
                "deal_ticket": item.get("deal_ticket"),
                "difference_type": item.get("difference_type"),
                "status": "DECISION_RECORDED",
                "decision": event["decision"],
                "reviewer_label": event["reviewer_label"],
                "decided_at_utc": event["decided_at_utc"],
                "rationale": event["rationale"],
                "evidence_refs": list(event["evidence_refs"]),
                "decision_is_reviewer_assertion": event["decision_is_reviewer_assertion"],
                "evidence_refs_verified": event["evidence_refs_verified"],
                "decision_effect": event["decision_effect"],
            })
    report = {
        "schema": REPORT_SCHEMA,
        "dossier_sha256": dossier_hash,
        "source_diff_sha256": dossier.get("source_diff_sha256"),
        "scope": dossier.get("scope"),
        "evidence": dossier.get("evidence"),
        "dossier_status": dossier.get("dossier_status"),
        "review_status": "ALL_ITEMS_HAVE_RECORDED_DECISIONS" if pending == 0 else "REVIEW_INCOMPLETE",
        "summary": {
            "total_items": len(rows),
            "decided_items": len(rows) - pending,
            "pending_items": pending,
            "decision_counts": counts,
            "ledger_event_count": verification["event_count"],
            "ledger_valid": verification["valid"],
            "last_event_hash": verification["last_event_hash"],
        },
        "items": rows,
        "reviewer_identity_authenticated": False,
        "decision_is_reviewer_assertion": True,
        "evidence_refs_verified": False,
        "decision_effect": "REVIEW_ONLY_NO_FINANCIAL_MUTATION",
        "source_authenticity": dossier.get("source_authenticity", "NOT_VERIFIED"),
        "source_completeness": dossier.get("source_completeness", "NOT_VERIFIED"),
        "difference_cause": dossier.get("difference_cause", "NOT_INFERRED"),
        "financial_ledger_mutation_allowed": False,
        "rules_activated": False,
        "execution_allowed": False,
        "limitations": [
            "A recorded decision is a reviewer assertion, not independently authenticated or an independently established fact.",
            "Evidence references are operator-supplied labels only; referenced files and their contents are not verified by this ledger.",
            "All-items-decided does not establish source authenticity, export completeness or correctness.",
            "This report is read-only and does not change the dossier, decision ledger or financial records.",
        ],
    }
    report["report_sha256"] = _sha256(_canonical(report))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a read-only MT5 export review status report")
    parser.add_argument("--dossier", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        dossier = json.loads(Path(args.dossier).read_text(encoding="utf-8"))
        report = build_review_status_report(dossier, args.ledger)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({
        "written": str(output),
        "report_sha256": report["report_sha256"],
        "review_status": report["review_status"],
        "execution_allowed": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

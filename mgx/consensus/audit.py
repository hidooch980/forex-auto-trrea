"""Audit rows for every consensus decision: one row per vote plus decision rows."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from mgx.consensus.engine import FinalDecision

AUDIT_SCHEMA = "mgx-consensus-audit.v1"


def audit_rows(decision: FinalDecision) -> list[dict]:
    base = {
        "schema": AUDIT_SCHEMA, "decision_id": decision.decision_id,
        "decision_time_utc": decision.decision_time_utc, "symbol": decision.symbol,
        "shadow_only": True, "execution_allowed": False,
    }

    def row(event: str, **fields) -> dict:
        out = dict(base)
        out.update({"event": event, "voter": "", "stance": "", "confidence": "",
                    "reason_code": "", "detail": ""})
        out.update(fields)
        return out

    rows = []
    consensus = decision.consensus
    if consensus is not None:
        for vote in consensus.votes:
            rows.append(row("CONSENSUS_VOTE", voter=vote.voter, stance=vote.stance.value,
                            confidence=vote.confidence, reason_code=vote.reason, detail=vote.detail))
        rows.append(row("CONSENSUS_RESULT", stance=consensus.side.value if consensus.side else "NONE",
                        reason_code=consensus.reason,
                        detail="passed=%s agree=%d directional_agree=%d opposite=%d participation=%d abstain=%d blocked=%s mean_conf=%.4f" % (
                            consensus.passed, consensus.agree, consensus.directional_agree,
                            consensus.opposite, consensus.participation, consensus.abstain,
                            "|".join(consensus.blocked_by) or "-", consensus.mean_confidence)))
    if decision.gate is not None:
        rows.append(row("RISK_GATE_VERDICT",
                        reason_code=(decision.gate.risk_reasons or ("RISK_GATE_PASSED",))[0],
                        detail="risk_reasons=%s lock_reasons=%s max_risk_pct=%.4f" % (
                            "|".join(decision.gate.risk_reasons) or "-",
                            "|".join(decision.gate.lock_reasons) or "-", decision.gate.max_risk_pct)))
    if decision.plan is not None:
        p = decision.plan
        rows.append(row("EXECUTION_PLAN", stance=p.side.value, reason_code="PLAN_OK",
                        detail="entry=%s lots=%s risk_pct=%s sl=%s tp=%s" % (
                            p.entry_price, p.lots, p.risk_pct, p.exit.stop_loss, p.exit.take_profit)))
    rows.append(row("CONSENSUS_DECISION", reason_code=decision.reason,
                    stance=decision.action.value,
                    detail="effective_risk_pct=%.4f" % decision.effective_risk_pct))
    return rows


def write_jsonl(rows: Iterable[dict], path: str | Path) -> int:
    count = 0
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for item in rows:
            handle.write(json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
            count += 1
    return count

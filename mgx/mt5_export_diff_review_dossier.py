"""Build a provenance-bound, offline human-review dossier for MT5 export differences."""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path
from typing import Any
from mgx.mt5_financial_reconcile import BROKER_FIELDS
SCHEMA = "mgx.mt5-independent-export-diff-review-dossier.v1"
DIFF_SCHEMA = "mgx.mt5-independent-export-diff.v1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
class ExportDiffDossierError(ValueError):
    """Invalid export comparison or review dossier input."""
def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()
def _validate_diff(report: Any) -> dict[str, Any]:
    required = {"schema","status","earlier_deals","later_deals","unchanged_deals","added_in_later","removed_from_later","changed_deals","completeness","difference_cause","scope","earlier_evidence","later_evidence","execution_allowed","limitations"}
    if not isinstance(report, dict) or set(report) != required: raise ExportDiffDossierError("diff_report_fields_invalid")
    if report["schema"] != DIFF_SCHEMA or report["status"] not in {"IDENTICAL_DEAL_SETS","DEAL_SET_DIFFERENCES_FOUND"}: raise ExportDiffDossierError("diff_report_schema_or_status_invalid")
    if report["execution_allowed"] is not False or report["completeness"] != "NOT_VERIFIED" or report["difference_cause"] != "NOT_INFERRED": raise ExportDiffDossierError("diff_report_safety_invariant_failed")
    for field in ("earlier_deals","later_deals","unchanged_deals"):
        if type(report[field]) is not int or report[field] < 0: raise ExportDiffDossierError(f"{field}_invalid")
    for field in ("added_in_later","removed_from_later"):
        values=report[field]
        if not isinstance(values,list) or any(not isinstance(x,str) or not x.isdigit() or int(x)<=0 for x in values): raise ExportDiffDossierError(f"{field}_invalid")
        if len(values)!=len(set(values)): raise ExportDiffDossierError(f"{field}_duplicate")
    changed=report["changed_deals"]
    if not isinstance(changed,list): raise ExportDiffDossierError("changed_deals_invalid")
    seen=set()
    for entry in changed:
        if not isinstance(entry,dict) or set(entry)!={"deal","fields"}: raise ExportDiffDossierError("changed_deal_entry_invalid")
        ticket,fields=entry["deal"],entry["fields"]
        if not isinstance(ticket,str) or not ticket.isdigit() or int(ticket)<=0 or ticket in seen: raise ExportDiffDossierError("changed_deal_ticket_invalid_or_duplicate")
        if not isinstance(fields,list) or not fields or any(x not in BROKER_FIELDS for x in fields) or len(fields)!=len(set(fields)): raise ExportDiffDossierError("changed_deal_fields_invalid")
        seen.add(ticket)
    scope=report["scope"]
    if not isinstance(scope,dict) or set(scope)!={"account","server","currency","period_start","period_end","timezone"} or any(not isinstance(x,str) or not x.strip() for x in scope.values()): raise ExportDiffDossierError("diff_scope_invalid")
    for side in ("earlier_evidence","later_evidence"):
        ev=report[side]
        if not isinstance(ev,dict) or set(ev)!={"manifest_ref","normalized_sha256","raw_sha256","mapping_version"}: raise ExportDiffDossierError(f"{side}_invalid")
        if any(not isinstance(ev[k],str) or not ev[k].strip() for k in ("manifest_ref","mapping_version")): raise ExportDiffDossierError(f"{side}_metadata_invalid")
        for key in ("normalized_sha256","raw_sha256"):
            if not isinstance(ev[key],str) or not SHA256.fullmatch(ev[key]): raise ExportDiffDossierError(f"{side}_{key}_invalid")
    if not isinstance(report["limitations"],list) or any(not isinstance(x,str) for x in report["limitations"]): raise ExportDiffDossierError("diff_limitations_invalid")
    has_diff=bool(report["added_in_later"] or report["removed_from_later"] or changed)
    if (report["status"]=="DEAL_SET_DIFFERENCES_FOUND") != has_diff: raise ExportDiffDossierError("diff_status_conflicts_with_details")
    return report
def build_mt5_export_diff_review_dossier(diff_report: Any) -> dict[str, Any]:
    report=_validate_diff(diff_report)
    actions=[]
    for ticket in report["added_in_later"]:
        actions.append({"item_id":f"ADDED:{ticket}","deal_ticket":ticket,"difference_type":"ADDED_IN_LATER","review_status":"PENDING","review_prompts":["Inspect both original broker exports and confirm declared filters.","Check whether the earlier export predates this deal or source sets differ.","Record supporting source row/page or terminal evidence."]})
    for ticket in report["removed_from_later"]:
        actions.append({"item_id":f"REMOVED:{ticket}","deal_ticket":ticket,"difference_type":"REMOVED_FROM_LATER","review_status":"PENDING","review_prompts":["Inspect both original broker exports and confirm declared filters.","Check for history corrections, export truncation, changed filters or source differences.","Do not classify the deal as invalid or missing without independent evidence."]})
    for entry in report["changed_deals"]:
        actions.append({"item_id":f"CHANGED:{entry['deal']}","deal_ticket":entry["deal"],"difference_type":"CHANGED_FIELDS","changed_fields":entry["fields"],"review_status":"PENDING","review_prompts":["Compare changed fields against both original broker exports.","Verify units, sign conventions, precision, timezone and normalization mapping.","Record whether a correction or transformation discrepancy is independently evidenced."]})
    dossier={"schema":SCHEMA,"dossier_status":"READY_FOR_HUMAN_REVIEW" if actions else "IDENTICAL_EXPORTS_REQUIRE_SCOPE_ACK","source_diff_sha256":_hash(report),"scope":report["scope"],"evidence":{"earlier":report["earlier_evidence"],"later":report["later_evidence"]},"comparison_summary":{"status":report["status"],"earlier_deals":report["earlier_deals"],"later_deals":report["later_deals"],"unchanged_deals":report["unchanged_deals"],"added_count":len(report["added_in_later"]),"removed_count":len(report["removed_from_later"]),"changed_count":len(report["changed_deals"])},"review_items":actions,"overall_disposition":"PENDING","reviewer_identity_authenticated":False,"reviewer_decisions_persisted":False,"source_authenticity":"NOT_VERIFIED","source_completeness":"NOT_VERIFIED","difference_cause":"NOT_INFERRED","financial_ledger_mutation_allowed":False,"rules_activated":False,"execution_allowed":False,"network_access_used":False,"limitations":list(report["limitations"])+["Dossier records review tasks only; it does not store authenticated reviewer decisions.","A human must inspect original exports and independently establish the cause of each difference.","No financial journal entry is added, removed, corrected, or reconciled by this dossier."]}
    dossier["dossier_sha256"]=_hash(dossier)
    return dossier
def main() -> int:
    parser=argparse.ArgumentParser(description="Build an offline MT5 export-difference review dossier")
    parser.add_argument("--diff-report",required=True); parser.add_argument("--output",required=True); args=parser.parse_args()
    try:
        report=json.loads(Path(args.diff_report).read_text(encoding="utf-8"))
        dossier=build_mt5_export_diff_review_dossier(report)
        target=Path(args.output); target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("x",encoding="utf-8",newline="\\n") as stream: stream.write(json.dumps(dossier,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\\n")
    except (OSError,json.JSONDecodeError,ExportDiffDossierError) as exc: parser.error(str(exc))
    print(json.dumps({"written":str(target),"dossier_sha256":dossier["dossier_sha256"],"execution_allowed":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
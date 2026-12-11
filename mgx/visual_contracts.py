"""Renderer-neutral, read-only visual contracts for MGX charts and flow graphs."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib, json, math, re
from typing import Any, Mapping

class VisualContractError(ValueError):
    """Invalid or unsafe chart/flow presentation contract."""

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_ALLOWED_OVERLAYS = frozenset({"CANDLE_SERIES","PIVOT","TRENDLINE","CHANNEL","SUPPORT_ZONE","RESISTANCE_ZONE","ORDER_BLOCK","FAIR_VALUE_GAP","LIQUIDITY_ZONE","BREAKOUT","PULLBACK","RETEST","RANGE","INDICATOR","SESSION","NEWS_EVENT","VOLUME_PROFILE"})
_ALLOWED_STATUSES = frozenset({"VALID","STALE","CONFLICTED","INVALID","UNKNOWN","CANDIDATE","CONFIRMED","BROKEN","EXPIRED","REJECTED"})

class FlowNodeStatus(str, Enum):
    PENDING="PENDING"; RUNNING="RUNNING"; PASS="PASS"; BLOCKED="BLOCKED"; FAILED="FAILED"; SKIPPED="SKIPPED"; UNKNOWN="UNKNOWN"

def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise VisualContractError(f"invalid_{field}")
    return value

def _utc(value: str, field: str="timestamp") -> str:
    if not isinstance(value, str): raise VisualContractError(f"{field}_must_be_utc_string")
    try: parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError as exc: raise VisualContractError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset()!=timezone.utc.utcoffset(parsed):
        raise VisualContractError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00","Z")

def _hash(value: str, field: str) -> str:
    if not isinstance(value,str) or not _SHA256.fullmatch(value): raise VisualContractError(f"{field}_must_be_sha256")
    return value

def _json_value(value: Any, depth: int=0) -> Any:
    if depth>8: raise VisualContractError("visual_payload_too_deep")
    if value is None or isinstance(value,(str,bool,int)):
        if isinstance(value,str) and len(value)>2048: raise VisualContractError("visual_text_too_long")
        return value
    if isinstance(value,float):
        if not math.isfinite(value): raise VisualContractError("visual_number_not_finite")
        return value
    if isinstance(value,(list,tuple)):
        if len(value)>512: raise VisualContractError("visual_array_too_large")
        return [_json_value(x,depth+1) for x in value]
    if isinstance(value,Mapping):
        if len(value)>128: raise VisualContractError("visual_object_too_large")
        out={}
        for key,item in value.items():
            if not isinstance(key,str) or not _ID.fullmatch(key): raise VisualContractError("visual_object_key_invalid")
            out[key]=_json_value(item,depth+1)
        return out
    raise VisualContractError("visual_payload_type_not_allowed")

def canonical_digest(value: Any) -> str:
    encoded=json.dumps(_json_value(value),sort_keys=True,separators=(",",":"),ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

@dataclass(frozen=True)
class EvidenceLink:
    evidence_id:str; source_id:str; dataset_hash:str; engine_id:str; engine_version:str
    quality_status:str; as_of_utc:str; record_ids:tuple[str,...]=()
    def __post_init__(self):
        for name in ("evidence_id","source_id","engine_id","engine_version"): _identifier(getattr(self,name),name)
        _hash(self.dataset_hash,"dataset_hash"); _utc(self.as_of_utc,"as_of_utc")
        if self.quality_status not in _ALLOWED_STATUSES: raise VisualContractError("evidence_quality_status_invalid")
        if not isinstance(self.record_ids,tuple) or len(self.record_ids)>1000: raise VisualContractError("evidence_record_ids_invalid")
        for value in self.record_ids: _identifier(value,"record_id")

@dataclass(frozen=True)
class ChartOverlay:
    overlay_id:str; overlay_type:str; status:str; source_engine:str; engine_version:str
    evidence_ids:tuple[str,...]; geometry:Mapping[str,Any]; created_at_utc:str
    confirmed_at_utc:str|None=None; invalidation:str|None=None; confidence_state:str="UNKNOWN"
    def __post_init__(self):
        _identifier(self.overlay_id,"overlay_id"); _identifier(self.source_engine,"source_engine"); _identifier(self.engine_version,"engine_version")
        if self.overlay_type not in _ALLOWED_OVERLAYS: raise VisualContractError("overlay_type_not_allowlisted")
        if self.status not in _ALLOWED_STATUSES: raise VisualContractError("overlay_status_invalid")
        if self.confidence_state not in {"UNKNOWN","UNSCORED","LOW","MEDIUM","HIGH","UNVALIDATED"}: raise VisualContractError("confidence_state_invalid")
        _utc(self.created_at_utc,"created_at_utc")
        if self.confirmed_at_utc is not None: _utc(self.confirmed_at_utc,"confirmed_at_utc")
        if self.invalidation is not None and (not isinstance(self.invalidation,str) or len(self.invalidation)>1000): raise VisualContractError("invalidation_invalid")
        if not isinstance(self.evidence_ids,tuple) or len(self.evidence_ids)>1000: raise VisualContractError("overlay_evidence_ids_invalid")
        for value in self.evidence_ids: _identifier(value,"evidence_id")
        if not isinstance(self.geometry,Mapping): raise VisualContractError("overlay_geometry_must_be_object")
        _json_value(self.geometry)

@dataclass(frozen=True)
class ChartViewSpec:
    symbol:str; timeframe:str; dataset_id:str; dataset_hash:str; as_of_utc:str
    display_timezone:str; engine_versions:Mapping[str,str]; overlays:tuple[ChartOverlay,...]
    evidence:tuple[EvidenceLink,...]; renderer_version:str; schema_version:str="1"
    def __post_init__(self):
        _identifier(self.symbol,"symbol")
        if self.timeframe not in {"M1","M5","M15","M30","H1","H4","D1","W1","MN1"}: raise VisualContractError("timeframe_invalid")
        _identifier(self.dataset_id,"dataset_id"); _hash(self.dataset_hash,"dataset_hash"); _utc(self.as_of_utc,"as_of_utc")
        if not isinstance(self.display_timezone,str) or not 1<=len(self.display_timezone)<=80: raise VisualContractError("display_timezone_invalid")
        _identifier(self.renderer_version,"renderer_version")
        if self.schema_version!="1": raise VisualContractError("chart_schema_version_unsupported")
        if not isinstance(self.engine_versions,Mapping) or len(self.engine_versions)>128: raise VisualContractError("engine_versions_invalid")
        for key,value in self.engine_versions.items(): _identifier(key,"engine_id"); _identifier(value,"engine_version")
        if not isinstance(self.overlays,tuple) or len(self.overlays)>5000: raise VisualContractError("chart_overlays_invalid")
        if not isinstance(self.evidence,tuple) or len(self.evidence)>10000: raise VisualContractError("chart_evidence_invalid")
        overlay_ids=[x.overlay_id for x in self.overlays]; evidence_ids=[x.evidence_id for x in self.evidence]
        if len(overlay_ids)!=len(set(overlay_ids)): raise VisualContractError("duplicate_overlay_id")
        if len(evidence_ids)!=len(set(evidence_ids)): raise VisualContractError("duplicate_evidence_id")
        known=set(evidence_ids)
        for overlay in self.overlays:
            if not set(overlay.evidence_ids).issubset(known): raise VisualContractError("overlay_references_unknown_evidence")
        for item in self.evidence:
            if item.dataset_hash!=self.dataset_hash: raise VisualContractError("evidence_dataset_hash_mismatch")
            if datetime.fromisoformat(_utc(item.as_of_utc).replace("Z","+00:00")) > datetime.fromisoformat(_utc(self.as_of_utc).replace("Z","+00:00")): raise VisualContractError("future_evidence_after_chart_cutoff")

@dataclass(frozen=True)
class FlowNode:
    node_id:str; node_type:str; label_key:str; status:FlowNodeStatus
    input_refs:tuple[str,...]=(); output_refs:tuple[str,...]=(); gate_reason:str|None=None; duration_ms:int|None=None
    def __post_init__(self):
        for name in ("node_id","node_type","label_key"): _identifier(getattr(self,name),name)
        if not isinstance(self.status,FlowNodeStatus): raise VisualContractError("flow_node_status_invalid")
        for refs in (self.input_refs,self.output_refs):
            if not isinstance(refs,tuple) or len(refs)>1000: raise VisualContractError("flow_node_refs_invalid")
            for ref in refs: _identifier(ref,"flow_reference")
        if self.gate_reason is not None and (not isinstance(self.gate_reason,str) or len(self.gate_reason)>1000): raise VisualContractError("flow_gate_reason_invalid")
        if self.duration_ms is not None and (isinstance(self.duration_ms,bool) or not isinstance(self.duration_ms,int) or not 0<=self.duration_ms<=86_400_000): raise VisualContractError("flow_duration_invalid")

@dataclass(frozen=True)
class FlowEdge:
    source_node_id:str; target_node_id:str; relation:str; condition:str|None=None; evidence_ids:tuple[str,...]=()
    def __post_init__(self):
        for name in ("source_node_id","target_node_id","relation"): _identifier(getattr(self,name),name)
        if self.source_node_id==self.target_node_id: raise VisualContractError("flow_self_edge_not_allowed")
        if self.condition is not None and (not isinstance(self.condition,str) or len(self.condition)>500): raise VisualContractError("flow_edge_condition_invalid")
        if not isinstance(self.evidence_ids,tuple) or len(self.evidence_ids)>1000: raise VisualContractError("flow_edge_evidence_invalid")
        for value in self.evidence_ids: _identifier(value,"evidence_id")

@dataclass(frozen=True)
class FlowGraphSpec:
    graph_id:str; as_of_utc:str; nodes:tuple[FlowNode,...]; edges:tuple[FlowEdge,...]
    evidence_ids:tuple[str,...]=(); schema_version:str="1"
    def __post_init__(self):
        _identifier(self.graph_id,"graph_id"); _utc(self.as_of_utc,"as_of_utc")
        if self.schema_version!="1": raise VisualContractError("flow_schema_version_unsupported")
        if not isinstance(self.nodes,tuple) or not 1<=len(self.nodes)<=1000: raise VisualContractError("flow_nodes_invalid")
        if not isinstance(self.edges,tuple) or len(self.edges)>5000: raise VisualContractError("flow_edges_invalid")
        if not isinstance(self.evidence_ids,tuple) or len(self.evidence_ids)>10000: raise VisualContractError("flow_evidence_ids_invalid")
        for value in self.evidence_ids: _identifier(value,"evidence_id")
        ids=[x.node_id for x in self.nodes]
        if len(ids)!=len(set(ids)): raise VisualContractError("duplicate_flow_node_id")
        known=set(ids); known_evidence=set(self.evidence_ids)
        outgoing={node_id:[] for node_id in known}; indegree={node_id:0 for node_id in known}
        for edge in self.edges:
            if edge.source_node_id not in known or edge.target_node_id not in known: raise VisualContractError("flow_edge_references_unknown_node")
            if not set(edge.evidence_ids).issubset(known_evidence): raise VisualContractError("flow_edge_references_unknown_evidence")
            outgoing[edge.source_node_id].append(edge.target_node_id); indegree[edge.target_node_id]+=1
        ready=[node_id for node_id,degree in indegree.items() if degree==0]; visited=0
        while ready:
            current=ready.pop(); visited+=1
            for target in outgoing[current]:
                indegree[target]-=1
                if indegree[target]==0: ready.append(target)
        if visited!=len(known): raise VisualContractError("flow_graph_cycle_detected")

def chart_manifest_digest(spec:ChartViewSpec)->str:
    if not isinstance(spec,ChartViewSpec): raise VisualContractError("chart_spec_required")
    payload={
        "schema_version":spec.schema_version,"symbol":spec.symbol,"timeframe":spec.timeframe,
        "dataset_id":spec.dataset_id,"dataset_hash":spec.dataset_hash,"as_of_utc":spec.as_of_utc,
        "display_timezone":spec.display_timezone,"engine_versions":dict(spec.engine_versions),
        "renderer_version":spec.renderer_version,
        "overlays":[{"overlay_id":x.overlay_id,"overlay_type":x.overlay_type,"status":x.status,
          "source_engine":x.source_engine,"engine_version":x.engine_version,"evidence_ids":list(x.evidence_ids),
          "geometry":_json_value(x.geometry),"created_at_utc":x.created_at_utc,
          "confirmed_at_utc":x.confirmed_at_utc,"invalidation":x.invalidation,"confidence_state":x.confidence_state} for x in spec.overlays],
        "evidence":[{"evidence_id":x.evidence_id,"source_id":x.source_id,"dataset_hash":x.dataset_hash,
          "engine_id":x.engine_id,"engine_version":x.engine_version,"quality_status":x.quality_status,
          "as_of_utc":x.as_of_utc,"record_ids":list(x.record_ids)} for x in spec.evidence]}
    return canonical_digest(payload)

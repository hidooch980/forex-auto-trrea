"""MGX research memory graph contracts; event-backed references, not a database."""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class MemoryKind(str, Enum):
    CLAIM = "CLAIM"
    EVIDENCE = "EVIDENCE"
    SOURCE = "SOURCE"
    DATASET = "DATASET"
    FORECAST = "FORECAST"
    OUTCOME = "OUTCOME"
    REVIEW = "REVIEW"
    CORRECTION = "CORRECTION"


@dataclass(frozen=True)
class MemoryNode:
    node_id: str
    kind: MemoryKind
    subject_id: str
    created_at_utc: str
    content_hash: str
    source_ids: tuple[str, ...] = ()
    confidence_label: str = "UNASSESSED"


@dataclass(frozen=True)
class MemoryEdge:
    from_id: str
    relation: str
    to_id: str


ALLOWED_RELATIONS = {
    "SUPPORTED_BY", "CONTRADICTED_BY", "DERIVED_FROM",
    "FORECAST_FOR", "RESOLVED_BY", "CORRECTS",
}


@dataclass(frozen=True)
class MemoryGraphReport:
    valid: bool
    errors: tuple[str, ...]
    node_count: int
    edge_count: int


def validate_memory_graph(nodes: Iterable[MemoryNode], edges: Iterable[MemoryEdge]) -> MemoryGraphReport:
    node_rows, edge_rows = tuple(nodes), tuple(edges)
    errors = []
    by_id = {}
    for node in node_rows:
        if not node.node_id or node.node_id in by_id:
            errors.append("missing_or_duplicate_node_id")
        else:
            by_id[node.node_id] = node
        if not node.subject_id or not node.created_at_utc or not node.content_hash:
            errors.append(f"incomplete_node:{node.node_id or 'unknown'}")
        if not node.source_ids and node.kind in {MemoryKind.CLAIM, MemoryKind.FORECAST, MemoryKind.OUTCOME}:
            errors.append(f"source_provenance_missing:{node.node_id}")
        if node.confidence_label not in {"UNASSESSED","LOW","MEDIUM","HIGH","CALIBRATED"}:
            errors.append(f"invalid_confidence_label:{node.node_id}")
    seen_edges = set()
    for edge in edge_rows:
        key = (edge.from_id, edge.relation, edge.to_id)
        if key in seen_edges:
            errors.append("duplicate_edge")
        seen_edges.add(key)
        if edge.from_id not in by_id or edge.to_id not in by_id:
            errors.append(f"dangling_edge:{edge.from_id}:{edge.to_id}")
        if edge.relation not in ALLOWED_RELATIONS:
            errors.append(f"unknown_relation:{edge.relation}")
        if edge.from_id == edge.to_id:
            errors.append(f"self_edge:{edge.from_id}")
        if edge.relation == "CORRECTS":
            source = by_id.get(edge.from_id)
            target = by_id.get(edge.to_id)
            if source and target and source.kind != MemoryKind.CORRECTION:
                errors.append("correction_edge_must_start_at_correction_node")
    return MemoryGraphReport(not errors, tuple(sorted(set(errors))), len(node_rows), len(edge_rows))


def trace_ancestors(node_id: str, edges: Iterable[MemoryEdge]) -> tuple[str, ...]:
    """Return deterministic transitive upstream IDs; cycle-safe."""
    incoming = {}
    for edge in edges:
        incoming.setdefault(edge.from_id, []).append(edge.to_id)
    visited, stack = set(), list(incoming.get(node_id, ()))
    while stack:
        current = stack.pop()
        if current in visited:
            continue
        visited.add(current)
        stack.extend(incoming.get(current, ()))
    return tuple(sorted(visited))

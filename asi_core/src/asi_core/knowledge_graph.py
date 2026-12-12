"""Typed, bounded, in-memory knowledge graph; no inference or external storage."""
from dataclasses import dataclass
from typing import Iterable


NODE_KINDS = frozenset({
    "ASSET", "HYPOTHESIS", "EVIDENCE", "SOURCE",
    "DECISION", "SPECIALIST", "ASSESSMENT",
})
RELATIONS = frozenset({
    "SUPPORTS", "CONTRADICTS", "DERIVED_FROM", "ABOUT",
    "PRODUCED_BY", "ASSESSES", "REFERENCES",
})


@dataclass(frozen=True)
class KnowledgeNode:
    node_id: str
    kind: str
    label: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class KnowledgeEdge:
    source_id: str
    relation: str
    target_id: str


class KnowledgeGraph:
    """Small deterministic graph with strict identifiers and bounded traversal."""

    def __init__(self) -> None:
        self._nodes: dict[str, KnowledgeNode] = {}
        self._edges: set[KnowledgeEdge] = set()

    def add_node(self, node: KnowledgeNode) -> None:
        if not isinstance(node, KnowledgeNode):
            raise TypeError("node must be a KnowledgeNode")
        if (not isinstance(node.node_id, str) or not node.node_id.strip()
                or not isinstance(node.label, str) or not node.label.strip()):
            raise ValueError("node id and label are required")
        if not isinstance(node.kind, str) or node.kind not in NODE_KINDS:
            raise ValueError("unsupported node kind")
        if not isinstance(node.evidence_ids, tuple):
            raise TypeError("evidence_ids must be an immutable tuple")
        if any(not isinstance(value, str) or not value.strip() for value in node.evidence_ids):
            raise ValueError("evidence references must be non-empty strings")
        if len(set(node.evidence_ids)) != len(node.evidence_ids):
            raise ValueError("duplicate evidence reference")
        if node.node_id in self._nodes:
            raise ValueError("duplicate node id")
        self._nodes[node.node_id] = node

    def add_edge(self, edge: KnowledgeEdge) -> None:
        if not isinstance(edge, KnowledgeEdge):
            raise TypeError("edge must be a KnowledgeEdge")
        for name in ("source_id", "target_id", "relation"):
            value = getattr(edge, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if edge.relation not in RELATIONS:
            raise ValueError("unsupported relation")
        if edge.source_id not in self._nodes or edge.target_id not in self._nodes:
            raise ValueError("edge references unknown node")
        if edge.source_id == edge.target_id:
            raise ValueError("self edges are not allowed")
        if edge in self._edges:
            raise ValueError("duplicate edge")
        self._edges.add(edge)

    def node(self, node_id: str) -> KnowledgeNode:
        if not isinstance(node_id, str):
            raise TypeError("node_id must be text")
        return self._nodes[node_id]

    def nodes(self) -> tuple[KnowledgeNode, ...]:
        return tuple(self._nodes[key] for key in sorted(self._nodes))

    def edges(self) -> tuple[KnowledgeEdge, ...]:
        return tuple(sorted(self._edges, key=lambda e: (e.source_id, e.relation, e.target_id)))

    def neighbors(self, node_id: str, *, relation: str | None = None) -> tuple[str, ...]:
        if not isinstance(node_id, str) or node_id not in self._nodes:
            raise KeyError(node_id)
        if relation is not None and (not isinstance(relation, str) or relation not in RELATIONS):
            raise ValueError("unsupported relation")
        found = {
            edge.target_id for edge in self._edges
            if edge.source_id == node_id and (relation is None or edge.relation == relation)
        }
        return tuple(sorted(found))

    def traverse(self, start_id: str, *, max_hops: int = 2, max_nodes: int = 50) -> tuple[str, ...]:
        """Return deterministic breadth-first reachable IDs, bounded against graph expansion."""
        if not isinstance(start_id, str) or start_id not in self._nodes:
            raise KeyError(start_id)
        if (not isinstance(max_hops, int) or isinstance(max_hops, bool) or max_hops < 0
                or not isinstance(max_nodes, int) or isinstance(max_nodes, bool) or max_nodes < 1):
            raise ValueError("traversal bounds must be non-negative/positive integers")
        visited = [start_id]
        frontier = [start_id]
        for _ in range(max_hops):
            next_frontier = []
            for current in frontier:
                for neighbor in self.neighbors(current):
                    if neighbor not in visited:
                        if len(visited) >= max_nodes:
                            return tuple(visited)
                        visited.append(neighbor)
                        next_frontier.append(neighbor)
            frontier = next_frontier
            if not frontier:
                break
        return tuple(visited)

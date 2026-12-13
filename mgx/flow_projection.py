"""Evidence-neutral flow graph projection from the canonical MGX engine registry.

The registry describes architecture contracts, not live runtime observations.
Consequently every projected node is UNKNOWN until a runtime observer supplies
verified execution telemetry in a separately defined contract.
"""
from __future__ import annotations

from mgx.financial_intelligence_architecture import ENGINE_CONTRACTS
from mgx.visual_contracts import FlowEdge, FlowGraphSpec, FlowNode, FlowNodeStatus


def build_engine_dependency_graph(*, as_of_utc: str, graph_id: str = "mgx-engine-dependencies") -> FlowGraphSpec:
    """Build a deterministic DAG from declared output-to-input contract matches."""
    contracts = tuple(ENGINE_CONTRACTS)
    nodes = tuple(
        FlowNode(
            node_id=contract.engine_id,
            node_type="ENGINE_CONTRACT",
            label_key=contract.name.replace(" ", "_").replace("&", "AND"),
            status=FlowNodeStatus.UNKNOWN,
            input_refs=tuple(contract.required_inputs),
            output_refs=tuple(contract.outputs),
            gate_reason="STATIC_REGISTRY_ONLY_RUNTIME_STATUS_UNKNOWN",
        )
        for contract in contracts
    )

    producers: dict[str, list[str]] = {}
    for contract in contracts:
        for output in contract.outputs:
            producers.setdefault(output, []).append(contract.engine_id)

    edges = []
    for consumer in contracts:
        for required in consumer.required_inputs:
            for producer_id in producers.get(required, ()):
                if producer_id == consumer.engine_id:
                    continue
                edges.append(FlowEdge(
                    source_node_id=producer_id,
                    target_node_id=consumer.engine_id,
                    relation="DECLARED_DATA_CONTRACT",
                    condition=f"shared_contract:{required}",
                ))

    # Deduplicate exact declarations without inventing a dependency where
    # producer output and consumer input names do not exactly match.
    unique = {
        (edge.source_node_id, edge.target_node_id, edge.condition): edge
        for edge in edges
    }
    return FlowGraphSpec(
        graph_id=graph_id,
        as_of_utc=as_of_utc,
        nodes=nodes,
        edges=tuple(unique[key] for key in sorted(unique)),
        evidence_ids=(),
    )

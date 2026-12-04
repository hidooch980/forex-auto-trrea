# MGX Research Memory Graph & Council Lifecycle — Phase 1

## Memory graph
- Typed nodes: claim, evidence, source, dataset, forecast, outcome, review and correction.
- Typed edges: supported-by, contradicted-by, derived-from, forecast-for, resolved-by and corrects.
- Validation rejects duplicate IDs, dangling references, unsupported relations, source-less claims/forecasts/outcomes and malformed correction links.
- Ancestor tracing is deterministic and cycle-safe.
- The graph is a validation/query contract only: no persistent graph database, embeddings, retrieval service, automatic memory writing or LLM is connected.
- A content hash is a reference/integrity field; it is not proof that the underlying source is truthful or that the hash is externally anchored.

## Council lifecycle
States: DRAFT -> ASSEMBLING -> ACTIVE_FOR_RESEARCH -> REVIEW_REQUIRED; councils can be suspended or closed under explicit transition rules. CLOSED is terminal.
- Seven distinct functions: chair, fundamental, technical, quant, news, liquidity and independent critic.
- Member identities must be distinct.
- Reviewer and veto officer must each be separate from members and from one another.
- A council can become ACTIVE_FOR_RESEARCH only after composition validation.
- ACTIVE_FOR_RESEARCH means permitted to conduct research only; it is not a trade or broker permission.

## Safety and production boundary
These modules define contracts only. No human or AI identities are provisioned, no council is staffed or launched, no data is fetched, and no durable store/queue is connected. Production requires authenticated identity, immutable event storage, access controls, retention policy, backup/restore, concurrency controls and adversarial tests.

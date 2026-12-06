# MGX Persisted Technical Research Pipeline

## End-to-end discovery
`discover_persisted_structure_hypotheses()` calls the canonical persisted evidence intake. It reads provider batches from `MGXIntegratedStore.load_provider_records()`, resolves source registry/health/revision at the same point-in-time cutoff, and delegates to store-owned GFIMAC fusion. Only a `READY_FOR_ANALYST_ASSEMBLY` snapshot reaches the confirmed-swing generator and the structural Order Block snapshot adapter. Both derive from the same accepted point-in-time GFIMAC snapshot. Missing or unhealthy evidence produces a blocked/insufficient report without hypotheses. Structural Order Block hypotheses are retained as related research context; they are not silently converted into MIEDS trade candidates.

## Controlled MIEDS assembly
`assemble_structure_hypothesis_for_mieds()` accepts only a hypothesis object present in that exact intake report and an analyst-authored MIEDS Opportunity draft. It replays both technical and structural generators from the supplied snapshot at assembly time and rejects a hypothesis that cannot be reproduced from that snapshot, even if a caller injects it into a forged intake report. It enforces exact opportunity ID, instrument, direction, setup type, timeframe and invalidation-condition alignment. Evidence ID tuples must contain unique, nonempty strings. The analyst must provide an explicit entry map, trigger state, supporting IDs and counter-evidence IDs. All evidence is reconstructed from the same persisted snapshot; generated pivot/confirmation/breakout support IDs cannot be omitted. An explicit `counter_evidence_reviewed=True` attestation is mandatory; an empty counter-record list means the reviewer declares no qualifying counter-record in this snapshot, not that the system discovered none. `reviewer_ref` is an attribution label only, not authenticated identity.

The function delegates to the existing store-owned MIEDS source-health/session scanner. Risk and prop inputs remain explicit and conservative; the returned MIEDS scan result is not the final financial or account approval. It must still pass the canonical financial research pipeline, Account Survival, verified prop rules, strategy validation, independent council and human approval gates.

## Persistence and authority
`persist_technical_research_assembly()` appends one idempotent Phase 3 `analysis_run` event containing both the `DISCOVERED` lifecycle transition and the explicit counter-review attestation, reviewer attribution, evidence IDs, related structural-hypothesis context IDs, snapshot cutoff and GFIMAC evidence hash. Keeping these fields in one append avoids a split lifecycle/review audit across two non-atomic writes. Reviewer attribution is not authenticated identity. This replay check protects against forged in-memory intake/report objects but does not replace a cryptographically authenticated user identity or external journal anchoring. No signal or order is created. Human review remains mandatory and `execution_allowed=False`.

## Limits
- The OHLC records must already exist in the provider-batch journal and have a reviewed source contract and recent-success health observation.
- No network provider, scheduler, polling service, market data credentials, broker account connector, UI or live execution is added.
- The reviewer reference is not an authenticated identity. Production approval, signed authorization, MFA and independent veto remain external blockers.
- A MIEDS scan candidate is only an internal research-stage result, never a trade recommendation or permission.

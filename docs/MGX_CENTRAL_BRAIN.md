# MGX Central Brain & Think-Tank Synthesis — Phase 1

## Scope and truthful status
This phase adds a deterministic coordination contract for aggregating research packets into one evidence-linked dossier. It does not instantiate AI agents, create staffed analyst roles, call LLMs, retrieve market/news data, connect a broker, persist dossiers, or execute trades. The sixteen thought roles are role blueprints, not sixteen running agents.

## Command architecture
- Owner/final approver: user.
- Central coordinator: ARIAN PRIME; coordinates work and prepares the consolidated dossier.
- Specialist layer: six market halls and twelve governed departments.
- Thought-role layer: sixteen distinct research mandates spanning strategy, macro, microstructure, price action, quant, risk, news verification, broker due diligence, crypto protocol, cross-asset correlation, strategy validation, behavioral-bias audit, data provenance, red-team criticism, independent risk veto and synthesis judging.
- Independent Risk & Audit retains veto; the coordinator and synthesis judge cannot override it.

## Synthesis rules
1. Every packet carries packet ID, department, specialist role, stance, evidence IDs, source IDs, dataset ID, as-of UTC, quality status and limitations.
2. Missing source/evidence, missing provenance, unknown department/hall, non-PASS data quality or missing required department coverage produces INSUFFICIENT_EVIDENCE.
3. Independent veto or hard risk flag produces BLOCKED_BY_RISK_OR_AUDIT.
4. Bullish and bearish evidence together produce CONFLICTED_NO_TRADE. No majority vote or weighted score can erase contradictory evidence.
5. A dossier that passes these structural gates becomes READY_FOR_HUMAN_REVIEW only. Its disposition remains RESEARCH_ONLY_HUMAN_REVIEW.
6. This module never produces a trade order, position size, profit probability or live authorization.

## Consolidated dossier
The dossier preserves unique evidence/source references, departments covered, stance set, unresolved limitations and governance flags. A future adapter may append the dossier to the intelligence ledger, but must use idempotent event IDs and protected durable storage. The current module does not write to the ledger.

## Next production gates
- Authenticated identity for every role and service account.
- Separate proposer, critic, risk-veto and audit identities.
- Durable queue, idempotent workers, retry/dead-letter and replay semantics.
- Strict schema/version compatibility and per-hall quotas.
- Protected persistence and independently anchored ledger checkpoints.
- Integration tests proving no route can bypass quality, approval or veto checks.
- Load tests and measured SLOs before capacity claims.
- Human review UI with complete evidence, counter-evidence, assumptions and unresolved issues.
- Keep live orders disabled; no credentials or external paid services.

## Implementation and test
- `mgx/think_tank.py`: sixteen thought-role blueprints, packet schema, role registry validation and fail-closed dossier synthesis.
- `mgx/tests/test_think_tank.py`: coverage for evidence, provenance, quality, risk veto, bull/bear conflict, required departments and unknown halls.
- Run: `python -m unittest mgx.tests.test_think_tank -v`.

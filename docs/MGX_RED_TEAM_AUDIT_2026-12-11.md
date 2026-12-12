# MGX Red Team Audit — 2026-12-11

**Scope:** Static, defensive source review of the feature branch. No broker account, live terminal, production service, external target, or order endpoint was attacked. No trading action was attempted.
**Branch:** `feature/mgx-unified-structure-2026-12-10`
**Execution posture:** Trading remains disabled. No merge, release, deployment, credential use, or external account action was performed.

## Executive summary

The reviewed source contains several strong fail-closed controls, but it is not production-ready. Two trust-boundary gaps must be closed before connecting real telemetry or relying on specialist council output as authenticated evidence.

## Findings

### RT-01 — Specialist identity and output provenance are not authenticated

**Severity:** HIGH (research-integrity risk; not a direct order-execution path)
**Affected:** `POST /api/mgx/agents/council/assess`, `mgx/agent_contracts/contracts.py`, `mgx/agent_contracts/council.py`

The API accepts specialist payloads from authenticated admin/trader/analyst users. Validation checks schema, allowed specialist IDs, scope, timestamp freshness, source-ID text, data-quality label, stance, and role completeness. It does not cryptographically bind a payload to a running agent identity, a trusted agent key, or independently verified source evidence. A caller can therefore submit five structurally valid fabricated reports and receive `WAIT_HUMAN_REVIEW`.

**Impact:** fabricated specialist reports may appear as a complete council assessment and influence human research review. The council has no order-submission interface and reports `execution_allowed=false`; this finding does not demonstrate a route to live orders.

**Mitigation committed:** council results now carry `provenance_status=UNVERIFIED_CALLER_SUPPLIED` in the core result, API response, and persisted event. A red-team regression test demonstrates that fabricated source identifiers do not become authenticated provenance.

**Required closure:** integrate an independently provisioned agent identity/signature verifier and evidence registry binding; reject or quarantine unsigned agent outputs for any trusted decision workflow. Until then, UI and downstream consumers must visibly retain the unverified status.

### RT-02 — Gateway peer identity is not yet bound to operating-system evidence

**Severity:** HIGH (pre-integration security blocker)
**Affected:** `mgx/contracts/gateway_challenge_store.py`, `docs/MGX_LOCAL_GATEWAY_PROTOCOL_V1.md`

The challenge store verifies that the peer identity tuple supplied to `consume_challenge` matches the tuple recorded at issuance and verifies an HMAC through a trusted key resolver. However, the store itself does not obtain the Windows named-pipe client PID, token SID, or executable image identity from the operating system. The protocol document explicitly says the Windows identity primitive is not yet called by a named-pipe server.

**Impact:** if a future adapter passes caller-controlled SID/image values as if they were OS-attested, tuple matching alone does not authenticate the local process.

**Required closure:** only a real named-pipe server may obtain the PID from the OS; it must derive SID and process identity from OS APIs, enforce owner-scoped pipe ACLs, validate executable identity, and pass those verified values into the challenge flow. Add Windows integration tests for wrong process, wrong SID, image replacement, reparse points, restart, and concurrent replay. Do not mark Gateway connected before these gates pass.

### RT-03 — Order journal hash chain is not an authenticated anti-tamper seal

**Severity:** MEDIUM (future execution/audit integrity)
**Affected:** `mgx/order_lifecycle.py`

The JSONL journal uses a SHA-256 hash chain, sequence checks, account/server binding, and fsync. This detects accidental corruption and many partial edits. Because the chain is unkeyed, a local attacker who can rewrite the entire journal can recompute the chain. The append path also does not itself establish a cross-process exclusive lock or an OS-enforced immutable file identity.

**Impact:** the journal should not be described as resistant to a privileged local attacker or as cryptographically non-repudiable evidence.

**Required closure:** before any execution-capable build, add owner-only ACL/permissions, symlink/reparse-point-safe file opening, single-writer process locking, and an authenticated external anchor (for example a protected signing key or independently stored checkpoints). Test full-file rewrite, truncation, path substitution, concurrent writers, and disk-full behavior.

### RT-04 — Manual source-health observations are self-reported, not provider verification

**Severity:** LOW (status interpretation)
**Affected:** `POST /api/mgx/sources/{source_id}/observations`, `mgx/source_health.py`

An admin can record a SUCCESS observation. The API response explicitly returns `provider_checked_by_server=false`, and the computed health label is `RECENT_SUCCESS_REPORTED`, not `CONNECTED` or `TESTED`. This is a useful safeguard, but every UI/export must preserve the word `REPORTED` and must not collapse this into verified provider connectivity.

**Disposition:** no exploit demonstrated in the reviewed implementation; keep the distinction covered by tests and UI contracts.

## Positive controls verified by source inspection

- `MGX_EXECUTION_BUILD_ENABLED` is hard-coded false in the reviewed MT5 EA source; entry and position-management paths return while it is false.
- The EA contains a second entry gate, final permission re-check, risk-state checks, and durable intent journaling before the broker call site.
- `mgx.authority.authorize` denies `LIVE_ORDER` for every role and denies owner-gated sensitive actions until a trusted approval adapter exists.
- The independent risk gate now requires distinct reviewer, risk-officer, and auditor signatures over one canonical payload. It only advances verified reviews to `READY_FOR_HUMAN_REVIEW`; it does not approve or execute. The trusted identity-to-key verifier remains an injected host dependency and is not yet deployed or wired to a production identity provider.
- The local Gateway challenge result explicitly sets `authorization_status=NOT_AUTHORIZED` and `execution_allowed=false`.
- Mutating control-center API routes reviewed require a session, role check, and CSRF token. Login uses per-source and per-source/account throttling; session tokens are opaque and only their hashes are stored.
- Research snapshot API labels operator-supplied data as unauthenticated; portfolio preview explicitly says caller-supplied inputs are not verified live account or venue data.

## Verification limits

This is a static source review plus a new regression test. It is not a penetration test against a deployed service, a Windows Gateway, an MT5 terminal, or an Android device. No CI result is asserted here. No claim is made that all files or all attack surfaces have been exhaustively tested.

## Release gate

Do not merge or enable trading until RT-01 and RT-02 are closed with trusted identity/evidence integration and independent tests. RT-03 must be closed before relying on the journal for execution-grade audit evidence. Keep all execution locks disabled.

## CI findings discovered during the audit

### RT-05 — Broker test workflow omitted its pinned pytest dependency

**Severity:** MEDIUM (CI reliability)
**Evidence:** The broker workflow's unittest step completed with 1,564 tests passing, but its next step failed with `No module named pytest`. The repository already has a hash-locked `requirements-ci.txt` for CPython 3.11, but the workflow used Python 3.12 and did not install it.

**Mitigation committed:** The workflow now uses Python 3.11 and installs `requirements-ci.txt` with `pip --require-hashes --only-binary=:all:` before running tests. The corrected workflow has not yet completed on the new commit; do not mark it fixed until CI passes.

### RT-06 — Existing risk capability adapter tests are failing

**Severity:** MEDIUM (test/behavioral verification blocker)
**Evidence:** A Python CI run reported five failures in `mgx/tests/test_risk_capability_adapters.py`: capability-set expectations differ from the actual canonical registry, and three risk-veto assertions receive `INSUFFICIENT_EVIDENCE` because the test request does not satisfy the full current capability/evidence contract. The failure is not caused by the new council provenance field.

**Disposition:** OPEN. Reconcile test fixtures and expected registry composition against the current canonical 12-capability set. Preserve the invariant that any explicit risk veto produces `NO_TRADE`, even when other required evidence is missing. Do not weaken the production gate merely to make tests pass. Rerun the complete suite after correcting the fixtures or underlying precedence defect.


### RT-07 — Boolean-to-number coercion in direct risk guard inputs

**Severity:** MEDIUM (risk-input integrity)

**Affected:** `mgx/risk_behavior_guard/guard.py`, `mgx/portfolio_risk_guard/guard.py`

Python treats `bool` as a subclass of `int`. The direct guard functions previously accepted boolean values in numeric fields and accepted truthy non-boolean safety flags. This could make malformed caller input look like a numeric account/risk measurement or a valid safety state.

**Mitigation committed:** Direct risk guards now reject booleans in numeric fields, require exact boolean safety flags, validate integer counters and validate policy-limit types/ranges. Regression tests cover boolean equity/risk/counter values, non-boolean safety flags, and boolean policy limits.

**Verification:** CI for the latest branch head is still running; do not mark this mitigation verified until the complete Python checks pass. The risk adapters also have their own explicit type checks, but this additional validation protects direct callers of the guard APIs.

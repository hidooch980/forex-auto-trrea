# MGX Whole-Project Reconciliation Audit — 2026-12-09

## Audit scope and evidence boundary

- Repository: `hidooch980/forex-auto-trrea`
- Canonical `main`: `2d110531b7e86c02d0b372c0857632b3c213801c`
- Audit branch: `audit/mgx-machine-inventory-2026-12-09`
- Audited branch head: `45ea060f80201fa62adb01d8cdb47e621a6b3c5b`
- PR: #235 (Draft, open, unmerged).
- The audit uses GitHub repository trees, source/document inspection, PR metadata, static scanners and exact-head GitHub Actions evidence. It does not claim that every source line was manually proven correct or that all external/runtime tests were performed.
- No changes were made to `main`; no PR was merged.

## Executive disposition

**WHOLE-PROJECT COMPLETION: NOT ESTABLISHED. WHOLE-PROJECT PERCENTAGE: UNASSESSED.**

The repository contains substantial offline/source-level research, risk, account, governance, MT5 and Control Center components. However, the evidence does not establish that all architecture blueprints are implemented, all modules are connected at runtime, all market-data collectors are operational, or the MT5 application is compiled and terminal-tested. A static inventory and green CI are evidence of repository structure and the named automated tests only.

The historical 35.7% figure refers to a separate demo milestone and is not a whole-project score. The previous 51% estimate is not accepted as an audited score.

## Canonical baseline and document drift

The live Git reference confirms `main` at `2d110531b7e86c02d0b372c0857632b3c213801c` (commit message: `docs: record PR199 merge and post-merge CI status`).

Two older documents require explicit reconciliation before being used as current branch guidance:

1. `docs/MGX_COMPLETION_AUDIT_2026-12-07.md` still names `93f7075d392a2f9d5cbda4613a5ac074a885376d` as canonical mainline. That SHA is historical and is not the current `main` observed in this audit.
2. `docs/MGX_IMPLEMENTATION_BASELINE.md` contains an earlier PR20–PR45 reconciliation map. It is useful as historical architecture/integration context but is not a current PR graph for the #200–#235 work.

Do not infer that either document is wholly invalid: retain its module-specific evidence, but use the current Git refs and this reconciliation for present-day branch and PR decisions. Update or supersede stale baseline statements in a separately reviewed documentation change.

## Static repository inventory

Exact-head workflow generated the structural inventory and dependency graph for `45ea060f80201fa62adb01d8cdb47e621a6b3c5b`.

| Metric | Observed value | Meaning / limitation |
|---|---:|---|
| Files scanned | 412 | Structural file count only |
| Python files | 268 | Includes application, module, test and tooling code |
| MQL5 files | 6 | Text-scanned; not compiler-validated |
| Test-related Python files | 127 | File classification, not unique test count |
| Documentation files | 117 | Presence does not establish implementation |
| Literal Control Center routes | 48 | Static decorator scan; dynamic routes may not be represented |
| Python modules in dependency graph | 268 | Static module-name model |
| Dependency edges | 1,522 | Syntactic import/include relationships |
| Locally resolved edges | 462 | Static resolution only |
| Python stdlib edges | 987 | Import classification |
| Declared third-party edges | 46 | Compared with discovered requirements files |
| External/undeclared edges | 25 | Not automatically missing dependencies |
| External/unresolved edges (combined category) | 27 | Requires manual resolution/classification |
| Static graph diagnostics | 0 | No scanner diagnostics; not proof of runtime correctness |

Scanner statuses are `STRUCTURAL_INVENTORY_ONLY` and `STATIC_DEPENDENCY_GRAPH_ONLY`. The inventory parser records top-level Python symbols and uses regular expressions for MQL5 and literal route discovery. The dependency graph does not execute imports. These outputs must not be used as a completeness percentage.

## Cross-module integration registry

The new registry defines 10 source-level integration edges, each linked to concrete source references and named regression tests:

1. provider batch → Phase 3 journal;
2. Phase 3 replay → GFIMAC;
3. persisted evidence → technical hypothesis;
4. analyst hypothesis → MIEDS;
5. MIEDS → financial research gate;
6. Account Survival → research gate;
7. Phase 2 services → Phase 3 journal;
8. OMNIBRAIN research → Phase 3 journal;
9. persisted evidence → Market Board;
10. local quote journal → read-only live market report.

Five explicit gaps remain in the registry: licensed live provider NOT_CONNECTED; persistent scheduler NOT_IMPLEMENTED; autonomous AI desks NOT_IMPLEMENTED; full research-to-EA runtime NOT_PROVEN; terminal validation NOT_AVAILABLE_IN_CI.

These are source-call/integration declarations with static validation. They are not proof of live runtime connectivity, independent authentication, a staffed agent fleet, or end-to-end production acceptance.

## Open pull-request graph

GitHub reported 36 open PRs (#200–#235); all 36 are Draft at audit time. The PR base-SHA relationships were checked against the current head SHA of each parent PR branch. Every child branch in the observed graph points to the exact current head SHA of its declared parent branch; no parent/child base mismatch was found in the returned open-PR set.

The graph is not one linear sequence. Important parallel branches:

- Account/prop rules: #200 → #201 → #202 → #203 → #204 → #205 → #206 → #207 → #208 → #209 → #210 → #211. PR #212 and #213 are sibling branches from #211; do not merge both without a patch-level overlap review. #213 is the later temporal dossier hardening path used by #214.
- MT5 lifecycle/reconciliation: #213 → #214 → #215. PR #216 and #230 are parallel children of #215. The deal-ledger/reconciliation chain continues #216 → #217 → #218 → #219 → #220 → #221 → #222 → #223 → #224 → #225 → #226. PR #227 and #228 are sibling children of #226; #229 is stacked on #228. Compare #227 and #228 before selecting or combining their changes.
- Read-only market room: #231 (main) → #232 → #233.
- Whole-project audit: #234 and #235 are separate branches from the same `main` SHA.

No PR was merged as part of this audit. Green checks on a stacked child do not mean its parent chain is merged or accepted. Do not merge by PR number alone. Review sibling overlap, safety boundaries, exact-head CI and dependency order before any owner-authorized merge.

Legacy PR1 and PR6 remain explicitly excluded from wholesale merge because their documented branch content includes an unapproved external MT5 account-data destination. Rebuild any future bridge from the current canonical baseline under a separately approved privacy-minimized design.

## Exact-head CI evidence for PR #235

For head `45ea060f80201fa62adb01d8cdb47e621a6b3c5b`, the following PR workflows completed successfully:

- Python checks: run `48375905872`;
- MGX Registry Tests: run `48375906012`;
- MGX Broker Intelligence Tests: run `48375906353`;
- MGX structural inventory: run `48375906155`;
- push-triggered Python checks: run `48375886855`.

The Python workflow log includes the repository's scripted Python test suites and reports successful completion. The registry and broker-intelligence workflows each report 1,099 tests passing. The structural workflow generated and uploaded inventory artifacts; artifact ID `16322700340` is the dedicated inventory workflow artifact. The main Python workflow also uploaded artifact ID `16322470435`.

This does not mean 1,099 unique tests across the entire repository: suites may be run by more than one workflow. The Python CI also emits expected command-line usage/error text from negative-path tests; the workflow conclusion is success. A Node.js deprecation warning was emitted by the artifact action; it did not fail this run.

CI proves only the commands and fixtures executed by those workflows. It does not prove licensed market data, a persistent scheduler, MetaEditor compilation, an EX5 binary, MT5 terminal/device operation, Strategy Tester results, broker-demo results, profitability, or production readiness.

## Whole-project status by workstream

| Workstream | Evidence-backed classification | Material unresolved acceptance |
|---|---|---|
| 12 departments / organizational architecture | Role contracts, registries and structural checks exist | No deployed/staffed autonomous agent fleet or approved runtime/tool identities |
| GFIMAC | Typed evidence, source-health and fusion source exists | Live/licensed adapters, operational source probes and real source coverage |
| MIEDS | Deterministic opportunity contracts, ranking and fail-closed paths exist | Production collectors, validated score calibration, complete pattern coverage and operational scanner |
| Technical analysis | Indicators, pivots, geometry, S/R, OB and some MTF/research paths exist | Complete regime/SMC/FVG/liquidity coverage, no-repaint proof and real-feed validation |
| News / macro / calendar | Schemas, event gates and import paths exist | Rights-cleared maintained feeds, revisions, freshness and operational outage handling |
| Quantitative research | Offline validation/fill simulation contracts exist | Trusted datasets, reproducible walk-forward/frozen OOS, multiple-testing controls and independent review |
| Account Survival / prop intelligence | Offline identity, snapshots, temporal review and risk gates exist in open branches | Authenticated firm/product/phase identity, current official rules and trusted reviewer identity |
| Portfolio / risk | Offline guards and exposure/stress primitives exist | Verified account-wide runtime scope, real snapshots and broker-side enforcement evidence |
| MT5 EA | Source hardening and source-contract CI exist | MetaEditor compile/EX5, terminal/restart/multi-chart, Strategy Tester and forward-test evidence |
| Financial reconciliation | Local deal/export/review components exist in open stacked branches | Real user-provided broker exports, authenticity/completeness and runtime fault injection |
| Control Center / Live Market Room | Local authenticated Control Center exists; #231–#233 are Draft | Actual MT5 acceptance and full chart/news/risk/event drilldown |
| OMNIBRAIN / councils | Orchestration and role blueprints exist | Persisted full synthesis, trusted independent reviewer identity and operational agent runtime |
| Governance / approvals | Policy and fail-closed primitives exist | Trusted IdP/MFA, signed scoped approval, replay protection across all sensitive boundaries |
| Persistence / backup | Local SQLite/hash-chain and local backup/restore code/tests exist | Off-device backup, external anti-rollback anchor and operational restore drill |
| Android / release | Android project/workflows exist | Current signed release, device tests and end-to-end update acceptance |
| Operations / production | Local zero-cost runbooks and readiness contracts exist | Provider, scheduler, monitoring, incident response and independent production acceptance |

## Ranked reconciliation and synchronization plan

### P0 — Baseline and branch hygiene
- Keep the static inventory and integration registry as evidence artifacts, not completion claims.
- Add a machine-readable weighted deliverable register mapping every deliverable to source paths, exact commit, tests, integration edges, dependencies, owner and external gates.
- Reconcile stale canonical references in older docs through a dedicated documentation PR.
- Review sibling PR pairs #212/#213, #227/#228 and #216/#230 for overlap and explicit supersession decisions.
- Maintain a dependency-aware merge queue; no bulk merge.

### P1 — Offline analytical core
- Expand cross-module tests from static AST call order to runtime SQLite fixtures for source-health, point-in-time replay, GFIMAC fusion, technical hypothesis, MIEDS, research gate and Account Survival veto.
- Test restart/reopen, duplicate IDs, corrupted records, stale/future evidence, missing source health, pagination boundaries and idempotent retry.
- Preserve WAIT/NO_TRADE and human-review-only behavior whenever evidence is incomplete or contradictory.

### P2 — Financial/account intelligence
- Test that risk and prop vetoes remain authoritative through persisted decision creation, replay and report rendering.
- Keep reviewer labels explicitly unauthenticated until trusted identity is provided.
- Do not activate rule updates automatically or unblock non-demo account profiles.

### P3 — Integration and governance
- Build a versioned contract matrix for APIs, journals, agents, Control Center and EA; identify each owner and source of truth.
- Add explicit end-to-end runtime tests only where local dependencies are available; label static-only checks accurately.
- Reconcile Control Center views with the same canonical store/reports and document missing drilldowns.

### P4 — External gates
- MetaEditor/EX5, MT5 terminal, Strategy Tester, broker demo, licensed providers, scheduler, external backup/anti-rollback, independent security/risk review and signed owner acceptance remain separately gated. GitHub CI cannot satisfy these.

## Non-negotiable safety invariants

- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`
- `execution_allowed=false`
- No order submission, demo order, live order, broker adapter activation or hosted runtime.
- Keep retail hedging-only account restriction; do not enable netting.
- Keep personal-real, prop-challenge and prop-funded execution profiles blocked in this research-only scope.
- No external account-data egress, paid API, VPS, hosted scheduler or recurring cost without explicit approval.
- Never fabricate prices, provider state, broker identity, prop rules, test evidence or production status.
- News, sentiment, chart patterns and council majority cannot override independent risk/security vetoes.

## Final status

**This is a repository and branch reconciliation checkpoint, not a completion certificate.** P0 structural inventory and source-level integration mapping are now present on PR #235 and exact-head CI is green. The full weighted deliverable inventory, full line-by-line code audit, runtime end-to-end acceptance and all external gates remain outstanding. Whole-project percentage remains **UNASSESSED**.

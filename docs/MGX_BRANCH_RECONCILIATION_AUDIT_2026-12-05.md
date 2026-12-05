# MGX Branch Reconciliation Audit — 2026-12-05

## Scope and evidence

This audit inspects GitHub PR metadata, base/head relationships, changed-file lists, mergeability flags and the exact-head CI result for PR44. It is a source-control topology audit, not a claim that every external/operational gate is satisfied.

## Canonical dependency chain

The currently intended linear implementation chain is:

`PR23/PR24 calendar work → PR25 source registry → PR28 MIEDS health gate → PR32 integrated source-health/backup store → PR33 control-center source API → PR34 canonical provider batch ingestion → PR36 research pipeline → PR37 account gate → PR38 audit persistence → PR39 account-source health → PR40 strategy validation → PR41 council → PR42 sizing/permission → PR43 prop-rule source gate → PR44 production-readiness evidence gate`.

PR24 is based on main and includes `mgx/session_calendar.py` plus its tests and the GFIMAC/MIEDS session integration. PR23 remains a separate open draft with the same calendar module/tests and is therefore a duplicate candidate; do not merge both independently without reconciliation.

PR25 is the source registry foundation. PR27 and PR28 both build on PR25 but implement separate health gates (GFIMAC and MIEDS). PR32 is based on PR28 and includes integrated source-health/backup logic and both GFIMAC and MIEDS health integration. PR27 therefore appears to be a competing/overlapping path whose distinct GFIMAC changes must be diff-reconciled against PR32 before any merge.

PR29–PR31 form an alternative `MGXLocalStore` line, while PR32–PR34 use `MGXIntegratedStore` and the shared SQLite database. These are competing persistence designs. The canonical line for subsequent PR36–PR44 is the `MGXIntegratedStore` line. Do not merge PR29–PR31 into it as-is; selectively port only independently useful behavior after API/schema/test comparison.

PR35 adds provider-batch endpoints to the control center on top of PR34, but its GitHub mergeability flag is false. PR36 is based directly on PR34, not PR35. Thus PR35 is not included in the PR36–PR44 dependency chain. Its endpoint changes must be reconciled into a fresh branch based on the canonical head after conflict review and API/security tests. Do not assume the provider batch API is part of the current canonical chain.

PR36–PR44 form the latest linear chain. PR44 targets PR43, and its head is `f59e4925b1f4e2262a896c91251b131161b80c1e`.

## Exact-head verification

PR44 exact-head GitHub Actions run `47494902984` (Python checks) completed with conclusion `success`. Its test job completed with no failed steps. This confirms the configured repository CI workflow passed for this exact commit; it does not prove live-provider, broker, scheduler, external-backup, MFA or MT5 operation.

## Mergeability and disposition

- PR20 and PR21: closed/merged historical foundation.
- PR23–PR44: open draft work; no merge performed in this audit.
- PR35: reported by GitHub as `mergeable=false`; requires conflict resolution before inclusion.
- PR29–PR31: competing local-store implementation line; hold pending selective reconciliation.
- PR23: overlapping calendar implementation; hold pending deduplication against PR24.
- PR27: overlapping GFIMAC source-health path; hold pending reconciliation against PR32.
- PR44: `mergeable=true` when inspected, but remains Draft and unmerged.

## Safety and operational gaps

The PR44 readiness assessor requires eight external evidence gates: authenticated market data, persistent scheduler/runtime, broker account snapshot, identity/MFA, external backup/hash anchor, MT5 compile/terminal test, realistic market backtest/fill simulation, and operational control center. Operator-supplied evidence references are not independently authenticated by the assessor. Complete evidence can only reach `READY_FOR_INDEPENDENT_REVIEW`; production authorization and order execution remain false.

## Required next actions

1. Reconcile PR23 vs PR24 calendar duplication and preserve one canonical implementation.
2. Diff PR27 against PR32 to ensure no unique GFIMAC health protection is lost.
3. Keep PR29–PR31 out of the canonical chain unless a documented feature-level port is justified.
4. Resolve PR35's merge conflict on a new branch based on the latest canonical head, then run control-center auth, provider-batch, replay and read-only safety tests.
5. Run exact-head CI for the final reconciled stack before requesting human approval to merge.
6. Obtain external evidence for operational gates; CI alone cannot close them.

## Governance

No PRs were merged, closed, retargeted or force-pushed by this audit. No live data, account, broker, external backup, MT5 terminal or execution capability was enabled.

# MGX Completion Roadmap and Exit Gates

Last reviewed: 2026-12-11
Repository: `hidooch980/forex-auto-trrea`
Working branch: `feature/mgx-unified-structure-2026-12-10`
Pull request: #245 (must remain open and Draft until the owner explicitly approves release/merge)

This is the execution control document for completing MGX. A stage is not complete because code exists; it is complete only when its exit gates are evidenced by tests, reviewed artifacts, and the required environment/device validation.

## Non-negotiable operating constraints

- One canonical MGX Core. No parallel decision core, second EA, or broker-side decision authority.
- MT5 EA is a terminal adapter only. The Windows Gateway is a security/transport boundary, not a decision engine.
- Android is a companion/monitoring interface; it does not place orders.
- Research remains read-only. `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, and `execution_allowed=false` remain locked.
- No live/demo orders, fabricated quotes, broker states, market data, source provenance, test results, or deployment claims.
- No VPS, hosting, paid APIs, or external runtime/database/SaaS without separate explicit approval.
- Never put signing keys, passwords, private keys, or credentials in source code, commits, or chat.
- No merge, release publication, or irreversible action without explicit owner approval.

## Stage plan

| Stage | Scope | Exit evidence | Current status |
|---|---|---|---|
| 1. Architecture and infrastructure | Canonical core, capability registry, typed data contracts, durable journal, backups, access control, versioning | Registry invariants; journal integrity and restore tests; threat model; no parallel authority | Partially implemented; continue audit |
| 2. Research intelligence | Market data quality, closed OHLC, chart geometry, indicators, news, macro/calendar, regime, cross-asset, opportunity scanning | Typed source-bound inputs; point-in-time tests; stale/conflict rejection; reproducible offline research | Partially implemented; no verified live feeds |
| 3. Specialist council and runtime | Watchdog, Skeptic, Chart, Sentiment, News; provider adapters; evidence lineage; contradiction and invalidation checks | Each specialist has a real deterministic or explicitly configured provider; missing provider fails closed; council tests; no fabricated output | Council contract/API and fail-closed provider runtime exist; production provider adapters and provenance verification remain incomplete |
| 4. Account and risk intelligence | Real/demo/prop account profiles, daily/max loss, drawdown, portfolio exposure, behavior limits, independent veto | Independent deterministic risk tests; broker/account identity provenance; account state freshness; fail-closed scenarios | Risk engines exist; broker/account runtime integration remains incomplete |
| 5. MT5 and EA integration | Read-only terminal telemetry, account identity, symbol specs, closed bars, command-channel threat model, lifecycle observer | Source safety tests; protocol versioning; replay/nonce/identity tests; MT5 terminal/device tests; no blocking tick handlers | Source contracts and read-only design exist; live terminal integration/device verification remains incomplete |
| 6. API and data integration | Auth, roles, CSRF, validation, idempotency, conflicts, audit, pagination, recovery | HTTP-level tests for success/400/401/403/409/422/503; route authorization coverage; durable persistence and recovery tests | Expanded HTTP-level auth, CSRF, schema, timestamp and idempotency tests; latest complete run on `ab195d3` passed 1,270 MGX tests plus 101 subtests and 110 Control Center tests plus 27 subtests (29 skipped) |
| 7. Verification and security audit | Unit/integration/security tests, static checks, replay, walk-forward, frozen holdout, backup/restore, adversarial review | All required CI green; independent audit; no critical/high unresolved findings; performance and reproducibility reports | CI is active; a green CI run is not live-market or device verification |
| 8. Android and Windows clients | Companion dashboard, Windows control center, signing, update verification, rollback | Reproducible builds; signed artifacts verified against owner-configured certificates; update/rollback tests; real device/OS validation | Debug APK and Windows engineering build pipelines exist; production signing credentials and device verification are not confirmed |
| 9. Operational readiness and handover | Runbooks, backup/restore, monitoring, recovery, release approvals, version policy | Owner-reviewed release checklist, verified signed artifacts, recovery drill, explicit approval | Not ready for production release |

## Execution order and dependencies

1. Close API and CI regressions first. Keep the hash-locked dependency set unchanged unless a reviewed necessity is demonstrated.
2. Finish data contracts and source lineage before enabling additional research consumers.
3. Build specialist runtime only on real, testable deterministic providers or explicitly configured local models. An unconfigured provider must return unavailable/NO_TRADE, never a synthetic report.
4. Bind account and portfolio risk only to authenticated, fresh account snapshots; user-entered examples remain previews.
5. Keep EA telemetry read-only until a separately versioned and threat-modeled command protocol has replay protection, authenticated peer identity, explicit owner authorization, and complete tests.
6. Complete Android/Windows engineering builds before requesting signing configuration. Signing remains owner-controlled and environment-gated.
7. Do not mark production-ready until terminal/device tests, signing verification, rollback, recovery, and owner acceptance are complete.

## Current verified checkpoint

- Commit `eb904dad3ce4f3baff1b64d320a1b9eb9cb385de`: HTTP API tests expanded to cover a timezone-naive timestamp (400) and conflicting idempotency key (409), in addition to the existing 401/403/422 and research-only response checks.
- Latest complete Python checks on commit `ab195d3`: **1,270 MGX tests passed with 101 subtests passed**; Control Center suite **110 passed, 29 skipped, 27 subtests passed**. Registry, broker-intelligence, and source-validation checks also passed. Pydantic request models use `ConfigDict`; Pydantic deprecation warnings were absent from the recorded test log.
- News article validation rejects credential-bearing, hostless, malformed-port and out-of-range-port HTTPS URLs, plus malformed/duplicate currency identifiers. API payload validation has matching strict checks and regression tests.
- Specialist contract validation rejects boolean/non-finite policy values, malformed source identifiers and invalid timestamps. The provider runtime now recursively freezes provider-visible evidence and requires every declared source to have corresponding evidence; new regression tests cover nested mutation and incomplete lineage.
- API specialist payloads now reject boolean/non-finite confidence values and boolean max-age values before Pydantic coercion.
- These newest runtime/API hardening commits are awaiting their own CI completion; previous green runs do not certify changes added after `ab195d3`.
- Windows engineering build and Android debug APK succeeded on `ab195d3`; artifacts are unsigned engineering/debug only. Signed production release remains skipped/gated.
- Commit `156beaf` hardens specialist input validation against boolean/non-finite policy values and malformed source IDs; `395acc1` adds regression tests.
- Commits `7cbcdcc` and `6576ffc` add a fail-closed specialist provider runtime and tests. It has no production providers configured; missing providers deliberately produce `NO_TRADE`.
- Windows engineering build on commit `785270080399f558266e987bd0a6f663485e747d`: completed successfully; this is an unsigned engineering build, not a signed production installer.
- Android debug APK on commit `785270080399f558266e987bd0a6f663485e747d`: completed successfully; signed-release job was skipped because production signing is gated.
- PR #245 remains open, Draft, and unmerged.
- No live broker connection, live market feed, MT5 terminal/device test, signed production APK/EXE, or production deployment is claimed by this checkpoint.

## Status vocabulary

Use only these labels in reports:

- `NOT_IMPLEMENTED`
- `SOURCE_IMPLEMENTED`
- `CI_BUILT`
- `CI_TESTED`
- `ANDROID_DEVICE_TESTED`
- `WINDOWS_DEVICE_TESTED`
- `SERVER_DEPLOYMENT_REQUIRED`
- `PRODUCTION_VERIFIED`
- `BLOCKED`

A build artifact is not a device test. A passing unit or CI test is not a live-data test. An unsigned engineering artifact is not a signed production release.

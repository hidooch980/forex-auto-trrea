# MGX Mobile — Architecture Decision Record

- Decision ID: MGX-ADR-MOBILE-001
- Status: ACCEPTED — product direction and architecture baseline
- Date: 2026-12-10
- Scope: Android companion application for the unified MGX platform

## 1. Decision

Build **MGX Mobile** as the Android companion/control application for MGX. It is not a second trading brain, a standalone trading platform, or an independent agent system. The single canonical decision authority remains **MGX Central Core**.

The Windows product name is **Meta_MGX_5.exe**. The project and central intelligence remain named **MGX**.

## 2. System topology

- **MGX Central Core:** the only canonical coordinator for analysis, evidence, agent and council outputs, risk/compliance vetoes, account context, decision records, and any future authorized command.
- **Meta_MGX_5 (Windows):** desktop environment integrating the official, appropriately licensed MetaTrader 5 terminal(s) with MGX.
- **MGX Mobile (Android):** companion interface for monitoring, analysis review, reporting, alerts, and owner-controlled approvals.
- **Secure MGX Gateway:** a future authenticated and encrypted communication boundary between clients and the one MGX Core. It is not considered implemented or deployed by this decision.
- **MT5 terminals and EA:** account/data integration endpoints. They do not become independent MGX decision engines.

Multiple brokers/accounts may require multiple official MT5 terminal instances. Credentials remain under owner control and must not be copied into insecure mobile storage.

## 3. Android product scope

The initial mobile product is read-only for trading activity and includes:
1. MGX status and dashboard.
2. Broker/account inventory and connection health.
3. Market-analysis and research-result viewing.
4. Technical and fundamental context.
5. Agent and council activity/evidence review.
6. Risk, drawdown, exposure, and prop-rule monitoring.
7. Positions and trade-history viewing.
8. Reports, decision history, and audit evidence.
9. Security, terminal, EA, and data-health alerts.
10. Version/update status.
11. Authenticated owner review of sensitive requests (approve/reject as a governance workflow only).

## 4. Explicit execution boundary

- Android must not independently generate trading signals, choose trade direction, size positions, or submit broker orders.
- No direct order placement from Android is in scope for the initial versions.
- An approval in the mobile application is not itself an order. Any future approved command must be created and authorized by MGX Central Core, validated against account identity, freshness, risk/compliance vetoes, idempotency, and owner authorization, then handled by the designated MT5 integration.
- Until a separately reviewed and explicitly owner-approved execution design exists, all execution locks remain closed:
  - `MGX_EXECUTION_BUILD_ENABLED=false`
  - `InpStartEnabled=false`
  - `InpAllowNewEntries=false`
  - `execution_allowed=false`
- Missing, stale, conflicting, unauthenticated, or unavailable core/gateway/account data must fail closed and must never be represented as live/verified.
- No demo or live orders are permitted during this implementation baseline.

## 5. Technology direction

- Native Android application using **Kotlin + Jetpack Compose**.
- Local cache for permitted non-secret display data; offline mode must clearly label cached/stale information.
- Android Keystore-backed protection for application secrets and biometric/device authentication where appropriate.
- Authenticated, encrypted gateway protocol; no public unauthenticated control endpoint.
- Notifications only for verified events delivered through an implemented channel.
- No paid hosting, external runtime, database, API, or subscription without explicit owner approval.

## 6. Delivery sequence

- **M1 — Foundation:** Android project, design system, navigation, build/test workflow, offline/demo-free empty states.
- **M2 — Read-only dashboard:** MGX health, accounts, terminal/EA health, risk summaries, reports.
- **M3 — Research view:** technical/fundamental evidence, scanner outcomes, agent/council decisions, WAIT/NO-TRADE visibility.
- **M4 — Secure gateway:** only after the central-core API contract, threat model, identity model, and deployment boundary are reviewed. No assumption of an existing server.
- **M5 — Owner governance:** authenticated approval/rejection request workflow, audit trail, replay protection, and explicit expiry. Approval does not bypass central risk vetoes.
- **M6 — Device validation and release:** Android device tests, security review, signed APK, versioning, recovery/update procedure.

## 7. Non-goals and constraints

- No second MGX Core or separate Android trading engine.
- No replacement or unauthorized redistribution of MetaTrader 5.
- No claim that MT5 runs natively on Android through this application.
- No fabricated prices, broker status, account data, connectivity, or test results.
- No installation, deployment, release publication, or paid infrastructure implied by this ADR.
- The Android app must remain compatible with the canonical MGX contracts and versioning policy.

## 8. Acceptance criteria

This decision is considered correctly implemented only when:
- Android is a client of the one MGX Core, not a peer decision authority.
- Initial mobile functions are read-only plus governance review.
- All displayed live data has provenance, timestamp, and freshness state.
- Offline/cached data is visibly distinguished from live data.
- No broker order path exists in the initial mobile release.
- Gateway security, owner identity, auditability, and failure behavior are tested before any remote control capability is enabled.

## 9. Current implementation status

This document records an accepted architecture decision only. It does **not** claim that an Android application, gateway, server, APK, device test, or deployment already exists.

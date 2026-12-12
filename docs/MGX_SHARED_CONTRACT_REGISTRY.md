# MGX Shared Contract Registry

**Status:** implementation baseline; compatibility checks are automated in CI. This document does not authorize trading or production deployment.

## Single authority

`mgx/contracts/registry.json` is the canonical version registry for the shared MGX data contract family. The registry currently declares contract family `MGX_SHARED_CONTRACTS`, version `1.0`, the six existing MT5 interchange schemas, and one non-execution message envelope:

- `audit_event`
- `closed_ohlc_v2`
- `deal_evidence`
- `order_lifecycle`
- `quotes_v2`
- `risk_state_v3`
- `message_envelope_v1` (schema defined; no transport implemented)

The JSON schemas remain the field-level source of truth. The registry does not replace them or claim that all listed transports are already connected end-to-end.

## Consumers and authority

| Consumer | Role | Authority |
|---|---|---|
| MGX Core | Validate, normalize, retain evidence, synthesize decisions | Sole decision authority |
| Meta_MGX_5 | Desktop control and monitoring | No independent decision authority |
| MGX Mobile | Mobile monitoring and authenticated requests when a secure gateway exists | No order submission or independent decision authority |
| MT5 EA | Terminal telemetry and constrained command adapter | No independent signal or strategy authority |

All four consumers currently declare contract version `1.0`. Android reads its BuildConfig contract version directly from the shared registry. The Windows build rejects a desktop version that disagrees with the registry. Python contract tests compare the registry, all schema versions, desktop metadata and Android Gradle configuration.

## Version policy

- **MAJOR:** breaking field, meaning, validation, authority or transport change. All consumers must explicitly support the new major version before rollout.
- **MINOR:** backward-compatible additive change. Optional fields must be documented and existing consumers must safely ignore them.
- Unknown versions, invalid provenance, stale data and incompatible account identity fail closed. No silent downgrade or inferred compatibility.
- The schema's own version and the product's app version are separate. A client may have a different app release version while implementing the same shared contract version.

## Transport truth

The registry records current MT5 file/CSV contracts. It does not claim that every stream is connected to desktop and mobile. The EA data contract documents the known quote and closed-OHLC ingestion paths and the remaining reader/bridge gaps for risk state, audit events, deal evidence and order lifecycle.

No authenticated MGX Core-to-EA command channel or secure mobile Gateway is declared by this registry. Mobile remains offline/read-only, and the EA remains a constrained adapter. Execution locks remain disabled.


## Shared message envelope V1 — schema only

`mgx/contracts/message_envelope_v1.schema.json` defines a common outer envelope for telemetry, evidence, research outputs, risk state, decision proposals, owner-approval requests, health and audit events. It is registered for all four consumers, but **no transport, sender, receiver, authentication or runtime validator is implemented by this schema change**.

Safety boundaries enforced by the schema:
- Only informational and request metadata message types are enumerated. `EXECUTE_ORDER` and equivalent execution message types are absent.
- Authentication is fixed to `UNVERIFIED`, integrity to `UNVERIFIED`, and authorization to `NOT_AUTHORIZED`. A message using this schema is never proof of identity, integrity or permission.
- Account identity is represented by an opaque 64-character keyed fingerprint, broker/server identity and account mode. Raw credentials and raw account login are not envelope fields.
- Terminal instance identity, producer/consumer identity, UTC occurrence/issue/expiry timestamps, monotonic sequence, correlation UUID and idempotency key are required.
- `expires_at_utc` must be later than `issued_at_utc`; receivers must validate this, maximum allowed lifetime, future clock skew, sequence monotonicity, duplicate idempotency keys and exact account/terminal binding at runtime. JSON Schema alone does not enforce these temporal or stateful checks.
- Unknown message types, schema versions, producers, account identities or terminal identities must be rejected. Fail closed; do not silently downgrade.

This is a wire-format proposal only. It must not be interpreted as a working bridge or as authorization for owner requests. Any future authenticated variant requires a separately reviewed security design, key lifecycle, replay protection, owner approval, and independent risk/compliance veto. No order command is introduced here.


## Core-side untrusted-envelope validator

`mgx/contracts/message_envelope.py` provides `validate_untrusted_envelope` for strict field-set, version, producer/consumer, account fingerprint, terminal identity, timestamp, expiry and trust-default checks. It rejects mismatched account/terminal context, stale/expired/future messages, excessive TTL, wrong receiver, unknown fields and any message type outside the non-execution allowlist.

The function deliberately returns the envelope with trust unchanged as `UNVERIFIED` / `NOT_AUTHORIZED`. It does not authenticate a sender, verify a signature, persist sequence/idempotency state, prevent replay across process restarts, authorize owner requests, or grant trading permission. Those require a separately designed authenticated transport and durable replay store. Callers must treat the result as untrusted input even after structural validation.


## Persistent replay guard — local Core-side milestone

`mgx/contracts/envelope_replay_store.py` adds a file-backed SQLite ledger. It validates an envelope first, then uses `BEGIN IMMEDIATE` to atomically reject reused message IDs, reused idempotency keys and non-increasing sequence numbers. Sequence scope includes receiver component/instance, producer component/instance, account fingerprint and terminal instance. SQLite WAL and FULL synchronous mode are enabled; state survives process/store re-open.

The store is single-host local persistence only. It is not a distributed replay service, cryptographic sender authentication, signature verification, tamper-proof audit storage, owner authorization, or trading permission. Database loss, corruption, or write failure must be treated as fail-closed by the caller. No network transport or EA/Desktop/Mobile integration is implemented. Trust remains UNVERIFIED / NOT_AUTHORIZED after successful recording.

## CI enforcement

The contract-schema test suite verifies:
1. Every registered schema exists and declares the registry contract version.
2. The schema inventory matches the registry.
3. Desktop metadata and Android BuildConfig generation use the same version.
4. Every consumer declares the same contract version.

Android CI is triggered when either the Android project or shared contract files change. Windows CI validates desktop metadata against the registry before building.

## Remaining integration work

- Define typed API/event envelopes for authenticated Core-to-desktop/mobile communication.
- Add explicit account/terminal identity, request correlation, timestamps, provenance and replay protection to any future command envelope.
- Resolve the documented CSV/JSONL lifecycle mismatch with a versioned adapter; do not silently reinterpret either format.
- Implement secure Gateway authentication and owner authorization before mobile requests can reach Core.
- Build end-to-end tests only after the actual transport exists. Contract registry checks are not proof of live connectivity or device runtime.

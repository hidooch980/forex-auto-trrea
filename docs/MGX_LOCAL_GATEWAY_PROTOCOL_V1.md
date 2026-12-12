# MGX Local Gateway Protocol V1 — Design Contract

**Status:** Proposed protocol specification; not implemented or runtime-verified.
**Scope:** Read-only MT5 telemetry between the existing EA adapter, the Windows Gateway in Meta MGX 5, and MGX Core.
**Authority:** MGX Core only. The Gateway is an identity/transport boundary, not a decision engine.
**Execution:** Prohibited. No order, trade, approval, or execution message exists in this protocol.

## 1. Non-negotiable invariants

- One MGX Core owns analysis, account state, risk, decisions, audit, and lifecycle.
- The existing MT5 EA is a constrained telemetry adapter. It must not make independent trade decisions.
- The Gateway may authenticate the local process boundary and attest read-only snapshots; it cannot approve or submit orders.
- All existing execution locks remain false. No protocol state can change them.
- Unknown versions, malformed frames, identity mismatch, stale data, replay, partial frames, or unavailable Core fail closed.
- No raw account login, password, investor password, broker credential, or key material may enter logs, frames, artifacts, or GitHub.
- No unauthenticated file/CSV or localhost HTTP fallback is permitted.

## 2. Components and trust boundaries

1. **MT5 EA adapter:** emits bounded read-only observations only. It holds no HMAC key and cannot mint attestations.
2. **Windows Gateway:** runs inside the existing desktop control center. It owns the owner-scoped named-pipe server, process/terminal allowlist, DPAPI-protected device key, snapshot normalization, and attestation generation.
3. **MGX Core:** validates the attestation, snapshot digest, device/epoch/terminal/account binding, freshness, and persistent replay state. It remains the only decision authority.

A named-pipe ACL and client process validation are necessary local controls, not proof against a compromised owner account, local administrator, or malware running with equivalent privileges.

## 3. Transport decision and framing

- Candidate transport remains a single-instance Windows named pipe, created by the Gateway and restricted by an explicit ACL to the paired owner SID.
- The EA may use the documented MQL5 FileOpen named-pipe client only after a real Windows/MetaEditor experiment proves bounded connect and read/write behavior. No blocking pipe operation may run in OnTick or OnTimer.
- The framing candidate is a 4-byte unsigned big-endian payload length followed by exactly that many UTF-8 JSON bytes. Multiple frames may follow on one connection. A receiver must reject zero-length frames, lengths above the configured cap, invalid UTF-8, duplicate JSON keys, non-object JSON, and trailing bytes within a frame.
- Proposed initial frame cap: 1 MiB, aligned with the existing snapshot importer line-size ceiling. This is a design limit, not a measured MT5 capacity.
- A receiver must assemble a complete frame before parsing it. Partial reads are normal transport behavior; EOF/disconnect before the declared length is a truncated frame and must be discarded, audited, and never partially ingested.
- No unbounded allocation, unbounded wait, implicit reconnect loop, or synchronous Core call is permitted on an EA event callback.
- If bounded non-blocking behavior cannot be demonstrated with the MQL5 client API, do not implement this transport in the EA. Keep telemetry disconnected; evaluate a narrowly scoped native IPC adapter only through a separate security review.

## 4. Connection and pairing state machine

Allowed states:

- `UNPAIRED`: no owner-approved device key or terminal binding.
- `LISTENING`: Gateway server is running with owner-SID ACL.
- `CLIENT_VERIFIED`: OS-reported client PID, token SID, and process image path match the configured allowlist.
- `TERMINAL_BOUND`: the connection is associated with an owner-approved terminal instance; caller-supplied IDs alone are insufficient.
- `CHALLENGE_ISSUED`: Gateway generated a cryptographically random 256-bit nonce with a short expiry.
- `TELEMETRY_ACCEPTED`: a complete, schema-valid, bounded telemetry frame has been received and associated with the verified local connection.
- `ATTESTED`: Gateway derived the opaque account fingerprint and generated the existing V1 snapshot attestation.
- `CORE_VERIFIED`: Core verified the MAC, digest, expected identity tuple, freshness, and atomically consumed replay/sequence state.
- `QUARANTINED` / `DISCONNECTED`: terminal failure states; no trusted snapshot is exposed.

The challenge is a freshness/correlation value, not a substitute for OS process authentication or a secret-based client MAC. The EA never receives the Gateway key. Gateway attestation is verified by Core using the separately provisioned trust relationship.

Any account switch, terminal switch, process identity change, Gateway restart, key rotation, challenge expiry, or connection loss invalidates the current session and requires a fresh handshake. A new identity epoch is required after key loss or owner re-pairing.

## 5. Message semantics

The wire protocol is telemetry-only. It may carry only:
- protocol version and message type;
- session/challenge identifier;
- terminal instance identifier and non-secret terminal build metadata;
- account mode and the minimum read-only account/position observations required by the snapshot contract;
- sequence and UTC observation time;
- bounded diagnostic status codes.

It must not carry:
- order requests, order modifications, close requests, trade signals, execution permissions, or owner approvals;
- passwords, raw account login, investor passwords, API keys, HMAC keys, or other credentials;
- arbitrary filesystem paths, shell commands, DLL names, or executable instructions.

The Gateway derives the account fingerprint locally. It must not trust an EA-supplied fingerprint as proof of account identity. The Gateway creates the snapshot digest and attestation; Core independently verifies them.

## 6. Limits and validation

The following are proposed V1 defaults and must be validated against real Windows/MetaEditor behavior before implementation:

| Control | Proposed rule |
|---|---|
| Frame payload | 1 MiB maximum |
| Challenge | 256-bit CSPRNG nonce; single use |
| Challenge lifetime | 30 seconds |
| Snapshot attestation TTL | Existing verifier limit; no more than 120 seconds |
| Sequence | Strictly increasing per device + epoch + terminal + account stream |
| JSON | UTF-8, object only, duplicate keys rejected, non-finite numbers rejected |
| Unknown fields/version | Reject; no downgrade |
| Rate limit | Bounded per connection and per owner session; exact values set after measurement |
| Reconnect | Explicit bounded backoff in Gateway; no busy loop in EA |
| Logging | Stable reason codes only; redact all identity and credential material |

The 30-second challenge lifetime and 1 MiB frame cap are conservative design proposals, not test results. Any change must be versioned and covered by tests.

## 7. Failure and recovery

- **Gateway absent / pipe unavailable:** EA remains disconnected and non-executing; no trusted account update.
- **Wrong SID, PID, image, or terminal:** reject and audit; do not retry as a different identity.
- **Partial frame / oversized frame / malformed JSON:** discard the whole frame; close or quarantine the session.
- **Challenge replay or expiry:** reject; issue a new challenge only after a fresh authenticated local connection.
- **Account or terminal switch:** invalidate session, increment/re-establish identity binding, and require owner policy checks.
- **Core unavailable:** Gateway may retain only bounded, non-authoritative diagnostic state; it must not label snapshots Core-verified or allow decisions from them.
- **Replay ledger failure / sequence rollback:** reject and preserve the last accepted Core state.
- **Key loss/corruption:** unpair and require explicit owner re-pairing; never silently create a replacement key.

## 8. Required verification gates

Before implementation can be marked complete:

1. Windows proof of named-pipe ACL and owner-SID restriction.
2. Process PID/token SID/image-path verification and wrong-process rejection tests.
3. MetaEditor proof for connect/read/write bounds, server absence, partial frames, disconnect, reconnect, and terminal shutdown; prove no event-loop stall.
4. Framing tests for exact boundary, zero length, oversized length, invalid UTF-8, duplicate keys, truncated frame, and trailing data.
5. Challenge freshness, one-time use, expiry, account switch, terminal switch, and Gateway restart tests.
6. DPAPI key custody, key rotation, loss, and re-pairing tests; no production key in CI or repository.
7. Core attestation, digest, identity binding, atomic replay, sequence rollback, concurrent duplicate, and restart tests.
8. End-to-end read-only telemetry test with a real terminal and no order-capable message path.
9. Security review confirms the Gateway has no order authority and all execution locks remain disabled.

Until these gates pass, this document is a design contract only. Do not claim that a Gateway, pipe, authenticated transport, EA exporter, or live telemetry integration exists.

## 9. Core-side single-use challenge proof binding

The Core persistence primitive binds the canonical HMAC transcript to the following exact fixed order: protocol version, Gateway session ID, challenge ID, device ID, key ID, identity epoch, server nonce, client nonce, OS-validated owner SID, OS-derived process image identity, owner-approved terminal instance ID, and the fixed `READ_ONLY_TELEMETRY` capability. Each field is UTF-8 encoded and prefixed by a 4-byte unsigned big-endian byte length after the domain separator. Device ID, key ID, and identity epoch are included in the MAC, not merely used to select a key. The stored key ID must also match the independently supplied handshake binding. Only one outstanding challenge is permitted per session; issuance expires any already-dead challenge before inserting a replacement. This is Core-side persistence logic only and does not prove that the Windows process identity values were derived from the OS.


## 10. Windows process identity primitive — source added, not integrated

The desktop package now contains `windows_peer_identity.py`, which uses Windows process/token APIs to read a PID's primary token SID and OS-reported executable image path. Its validator requires an exact owner-SID match and an exact canonical local image-path allowlist. It rejects malformed PIDs, malformed SIDs, unavailable/non-regular paths, reparse-point image paths, and UNC image paths.

The associated tests are Windows-only and cover the current process identity, exact allowlist acceptance, wrong SID, wrong image, and malformed inputs. They are skipped on non-Windows runners.

**Important boundary:** this primitive is not yet called by a named-pipe server. A future server must obtain the client PID from the OS named-pipe API and pass that PID directly; it must never accept a PID supplied by an EA frame. Exact path allowlisting is not code-signature verification and does not protect against a privileged local attacker replacing an executable at the same path. Terminal/account binding, file identity/signature validation, pipe ACL enforcement, DPAPI blob persistence, and end-to-end handshake remain unimplemented. This addition does not create a Gateway, authenticate telemetry, or authorize execution.

# MGX Production Readiness Gate

**Status:** Source and CI verified at code baseline `8e374c1e9258a0a8b375cc7831731531e1d7c184`; external operational gates remain blocked.  
**Purpose:** Prevent operational gaps from being represented as production-ready.

## Latest verified repository evidence

The current branch CI evidence was observed on commit `8e374c1e9258a0a8b375cc7831731531e1d7c184`:

- Python checks: passed. The run included the broker directory tests (21 passed), the main MGX test suite (114 passed, 29 skipped, 27 subtests passed), and the listed risk, portfolio, journal, chart, MIEDS, account-survival, and broker tests.
- MGX Registry Tests: passed.
- MT5 EA Source Validation: passed. This is source-contract validation and packaging, not MetaEditor compilation or terminal execution.
- Windows Engineering Build: passed. The artifact is explicitly an unsigned engineering artifact; it is not a signed installer or device-tested release.
- Android APK: debug APK build and release-variant compilation passed. The `signed-release` job was skipped on this non-tag event; no signed production APK was produced.
- The separate Broker Intelligence workflow reported failure with zero jobs. Its two broker test groups did run successfully inside the main Python checks, so the no-job workflow result remains a workflow/check-suite anomaly rather than a broker test failure.

These results establish CI verification only. They do not establish live service availability, deployment, production signing, or real-device operation.

## Gateway identity implementation boundary (Red Team update)

The repository now contains `apps/control_center/desktop/windows_peer_identity.py`, an OS-query helper that opens a process by PID, reads its primary-token user SID, obtains the OS-reported image path, and checks an exact canonical-path allowlist. Its Windows-only tests cover the current process, a wrong SID, a wrong image path, and malformed PID/allowlist inputs. The Windows engineering CI job reported these test steps successful on its runner.

This is meaningful source-level progress, but it is not yet end-to-end named-pipe peer authentication:

- `inspect_windows_process(pid)` accepts a PID argument. The repository has not demonstrated a named-pipe server that obtains that PID directly from the connected pipe using the Windows API (for example, `GetNamedPipeClientProcessId`) and passes it without trusting a frame field.
- The peer helper checks SID and canonical executable path; it does not establish Authenticode signer identity or pin a cryptographic image hash. Exact path alone does not prevent replacement of the executable at that path by an actor who can modify the installation directory.
- The helper is not shown wired into challenge issuance/consumption as a mandatory host-side precondition. The challenge store deliberately treats supplied `owner_sid` and `process_image_identity` as caller-provided bindings and documents that the caller must validate them first.
- The CI tests run on a Windows runner, but they are not adversarial tests of a live pipe server, cross-session access, remote pipe access, PID reuse, executable replacement, or a complete handshake.

Required acceptance tests before treating Gateway identity as operational:

1. Implement a local-only named-pipe server with an explicit restrictive DACL; deny remote/network clients and unintended logon sessions.
2. Obtain the connected client PID from the pipe handle via the OS API; never accept PID/SID/image identity from JSON or another caller-controlled frame.
3. Query SID and executable identity from the same opened process handle; define and test behavior for process exit/PID reuse during validation.
4. Verify an approved signer or pinned binary digest and protect the installation directory against untrusted modification; do not rely on path equality alone.
5. Bind the validated host identity to challenge issuance and consumption, and fail closed if validation is absent or errors.
6. Add Windows integration tests for unauthorized SID, wrong image/signer, remote client, other session, replay, process replacement, and pipe ACL bypass attempts.

Microsoft's named-pipe guidance confirms that pipe access is governed by security descriptors and that pipes can be remotely accessible unless local-only access is enforced. Its impersonation guidance also requires checking impersonation API failures and reverting the thread security context. See the platform references in the project security review.

## Explicit unresolved security and operational blockers

- Windows Gateway challenge fields include `owner_sid` and `process_image_identity`, but the repository-side protocol primitive does not itself prove those values came from the Windows operating system. Production use requires an OS-bound host implementation and adversarial tests against caller spoofing.
- The independent risk gate requires a trusted role/identity-bound signature verifier. That verifier is still an injected dependency, and the gate is not integrated as an operational approval path in the central orchestrator.
- The central orchestrator currently hard-codes `independent_review_complete=False`; it always returns `execution_allowed=False` and `command=None`.
- The local SQLite journal has append-only triggers and a verifiable hash chain, but privileged replacement of the database file remains possible. An independently protected external checkpoint and restore drill are still required.
- The production-readiness assessor is an evidence validator, not a live probe. It does not authenticate data providers, broker accounts, MT5 terminals, identity providers, or external backups.

## Required external gates

The readiness assessor requires explicit evidence for all of the following:

1. Authenticated live market-data provider.
2. Persistent scheduler/runtime with monitored retries and recovery.
3. Broker account snapshot adapter with account identity and freshness controls.
4. Trusted identity, MFA, scoped approvals and independent veto identity.
5. External backup target plus independently protected hash anchor.
6. MetaEditor compilation and real MT5 terminal/device tests.
7. Market-data backtester with realistic fills, spread, commission, swap, funding, slippage and market impact.
8. Operational control-center workflows and monitoring.

## Assessment semantics

The function mgx.production_readiness.assess_production_readiness() accepts typed evidence rows with a gate name, verification flag, evidence reference, verification timestamp and optional expiry.

- Missing, unverified, malformed, future-dated or expired evidence blocks readiness.
- Duplicate gate evidence is rejected.
- Complete evidence yields only READY_FOR_INDEPENDENT_REVIEW.
- The assessor always returns production_authorized=False and execution_allowed=False.
- A caller-provided evidence reference is not independently authenticated. This module does not probe a provider, inspect a broker account, validate an MT5 terminal, verify a digital signature or grant owner approval.

## Operational acceptance requirements

Before any gate can be considered externally satisfied, an independent reviewer must inspect the referenced artifact and confirm its provenance, scope, timestamp and reproducibility. For live providers and broker adapters, require authenticated read-only probes and failure/recovery tests. For MT5, retain compiler output and terminal logs from the exact release artifact. For backups, perform a restore drill to a separate destination and verify the external hash anchor.

## Current known posture

This repository's CI can test source contracts but cannot establish a continuously running service. No live market provider, broker account connection, external backup service, trusted identity provider, MT5 terminal, or production scheduler is implied by a passing CI run. Live order execution remains disabled.


## Ten-step Red Team and CI checkpoint — 2026-12-11

**Reviewed branch head:** `d8c1209f6fccba1593af247c9ccbd18a83c21bb3`  
**PR:** #245 — open, Draft, unmerged.  
**Scope:** repository/code review and hosted CI evidence only; not a live penetration test or production certification.

1. **Main Python CI — PASS.** Run `48868043332` completed successfully on the reviewed head. Its job completed Python compilation and the listed MGX research, risk, broker, journal, control-center and integration test steps. The newly added verifier-outage test is included in this run.
2. **MT5 EA source validation — PASS.** Run `48868043089` validated source safety contracts and packaged reviewed source. The artifact is not a compiled `.ex5`; MetaEditor compilation and terminal execution were not performed.
3. **Windows engineering build — PASS.** Run `48868037703` completed launcher, update-manifest, account-identity HMAC, DPAPI, Windows Gateway peer-process identity and storage ACL tests, and built the desktop engineering executable. This does not establish a deployed or signed production installer, nor a live named-pipe handshake.
4. **Registry CI — PASS.** Run `48868018800` completed deterministic registry tests.
5. **Android CI — DEBUG BUILD PASS / SIGNED RELEASE SKIPPED.** Run `48868018677` built the debug APK and verified release-variant compilation; the signed-release job was skipped. No signed production APK or device test is established.
6. **Independent risk verifier outage — TESTED IN CI.** The new test injects an exception separately for reviewer, risk officer and auditor; the Python CI run passed. Each failure must remain BLOCKED with no approval and no execution authority. The verifier itself remains an injected host dependency, not a connected production identity provider.
7. **Risk veto and data-integrity routing — SOURCE/TEST REVIEWED.** Existing tests cover independent veto, conflicting research, stale/invalid evidence and fail-closed capability errors. The central orchestrator keeps `independent_review_complete=False`; its result always has `execution_allowed=False` and `command=None`.
8. **Gateway identity boundary — BLOCKED FOR PRODUCTION.** Windows process-identity helper and its Windows CI tests exist. The challenge store still accepts caller-supplied SID and process-image identity values; a live local named-pipe server obtaining the client PID from the pipe handle and binding OS-validated identity into challenge issuance/consumption is not demonstrated. Do not treat protocol-level binding as OS authentication.
9. **Journal and recovery — PARTIAL.** Durable journal, hash-chain and backup/restore test steps passed in Python CI. A privileged actor able to replace the local database file can still defeat a purely local trust anchor. Independently protected external checkpoints and a separate-target restore drill remain outstanding.
10. **Broker workflow anomaly and production dependencies — OPEN.** The separate Broker Intelligence workflow produced two failed push runs (`48868035267`, `48868007608`) with zero jobs returned by the Jobs API. This is recorded as an unresolved workflow/check-suite anomaly; it is not evidence that broker tests failed, because broker governance and directory test steps passed inside the main Python CI run. No root cause is asserted.

### Gate summary at this checkpoint

- **Verified in hosted CI:** Python test workflow, Windows engineering workflow, MT5 source validation, registry tests, Android debug build/release-variant compilation.
- **Not verified:** signed Android release, physical Android installation, MetaEditor compile, MT5 terminal operation, production named-pipe authentication, production identity provider, live market/news data, broker account reconciliation, persistent deployed scheduler, external backup anchor, live order route.
- **Execution posture:** remain disabled. No live broker order path, account authorization, or production readiness is established by these CI results.
- **Next engineering priorities:** (a) resolve the zero-job Broker Intelligence workflow from workflow/run metadata without speculative edits; (b) implement and adversarially test OS-bound named-pipe peer authentication; (c) integrate a trusted identity/role verifier without making the research gate an execution permit; (d) add independently protected journal checkpoints and restore evidence; (e) add tests that assert no source route can produce an executable order command.


## Follow-up audit — workflow registration and execution-route invariants

**Reviewed head:** `0d33e3fdca643128fa05aa6caea46d7e5e9a88c3`.

- The dedicated Broker Intelligence workflow exists and is marked active by GitHub. Its latest push run (`48870741548`) is marked failed while the Jobs API returns an empty job list. This does not identify a failed test or a job-level error.
- The PR base branch `feature/one-ea-four-account-profiles-2026-12-09` contains an older copy of the workflow: it only lists `mgx/metatrader-ea-offline-v1` under push branches and does not include the newer readiness-document path or broker-directory pytest step. The feature head has a different workflow definition. This base/head workflow-definition mismatch is confirmed; whether it explains the zero-job push run is **not established**.
- The main `.github/workflows/ci.yml` contains broker due-diligence tests, broker-directory pytest tests, and a full MGX pytest compatibility run. The separate workflow is therefore currently redundant for core test coverage, although its independent check remains desirable.
- Source review of `mgx/orchestrator.py` confirms all returned core and MIEDS results set `execution_allowed=False` and `command=None`; independent review is hard-coded incomplete. Existing tests assert risk veto precedence, conflict-to-NO_TRADE, candidate-only human review, and no-command behavior. No order-submission interface is exposed by this orchestrator module.
- This is a bounded source review, not a whole-repository proof that no EA or external adapter can submit orders. MT5 source validation remains a separate CI check, and no real terminal was available for runtime inspection.

### Safe disposition

Do not infer a production broker feed or broker-order integration from the broker directory. Its catalog and user-maintained server names are research/discovery metadata; no verified live account connection is established. Keep the broker workflow anomaly open until a run with a real job and explicit test results is observed. Avoid speculative workflow edits or changing the PR base branch merely to make the check green.


## MT5 EA execution-path audit — explicit distinction

**Reviewed source:** `mt5/Experts/MGX_Risk_Manager.mq5` at the audited feature head.

- The EA source **does contain** broker-facing trade operations: `trade.Buy`, `trade.Sell`, `trade.PositionModify`, and `trade.OrderDelete`. Therefore it would be inaccurate to describe the entire repository as having no order-submission code.
- The current source-level execution build switch is `#define MGX_EXECUTION_BUILD_ENABLED false`; both user inputs `InpStartEnabled` and `InpAllowNewEntries` default to `false`.
- Runtime arming requires the compile-time switch, both inputs, and account-profile validation. The last-moment entry guard rechecks state, account permissions, terminal connectivity and both inputs immediately before the Buy/Sell calls.
- In the current Stage A source, the tick handler returns before invoking local signal generation, entry, break-even, trailing-stop or position-management paths. The source also emits a diagnostic that the authenticated MGX command channel is not implemented.
- Existing source-contract tests assert the disabled defaults, compile-time gate ordering, the entry guards and the absence of `PositionClose`. The current CI run's MT5 EA source validation passed; it is a static/source check, not a MetaEditor compile or a live terminal test.

**Red-team boundary:** the source contains potentially executable trade functions behind a compile-time false switch. A future source edit that flips that switch or weakens its guards could change the safety posture. Keep the build switch false and require a separately reviewed, explicitly approved execution build before any future broker-facing activation. No such activation was performed in this audit.


## Follow-up Red Team — residual-order cancellation lock

**Reviewed head:** `edb6a13f1fb2ce02676534843eb1a20494167dc6`.

- Full EA trade-mutation inventory found exactly one each of `trade.Buy`, `trade.Sell`, `trade.PositionModify`, and `trade.OrderDelete`; no `trade.PositionClose` call exists in the EA source.
- Entry submission and position modification have direct compile-time Stage A guards. The residual partial-fill cancellation helper previously relied on `runtimeEnabled`, which is initialized from the compile-time switch and remains false in this build. The event handler can call the helper after a deal event, so the helper now has its own explicit `!MGX_EXECUTION_BUILD_ENABLED || !runtimeEnabled` early return before `trade.OrderDelete`.
- `OnTradeTransaction`'s `TRADE_TRANSACTION_ORDER_DELETE` branch only reads broker history and records lifecycle confirmation; it does not submit another broker mutation.
- Added regression assertions in `mt5/tests/test_ea_source.py` and updated the order-lifecycle contract test to require the direct compile-time cancellation lock.
- The initial CI run exposed one stale source-contract assertion that expected the former runtime-only guard. That assertion was updated to require the stronger compile-time plus runtime guard. The subsequent MT5 EA source-validation job passed on the reviewed head; this is static source validation, not a MetaEditor compile or terminal test.
- Execution remains disabled. No broker request, cancellation, terminal connection, or live trading was performed.

**Remaining limitation:** the EA source still contains dormant broker-facing operations for a future separately reviewed build. Keep the compile-time switch false; do not treat source validation as production authorization.


## Follow-up Red Team — MGXCore capability boundary

**Reviewed head:** `2c4a72e5054bf88caa8fd0652df5e735098fccdb`.

- `MGXCore.run_research` invokes registered `CapabilityBinding.run` Python callables in-process. The core validates the returned evidence packet and fails closed on exceptions or malformed output, but Python callables are not sandboxed and the type contract cannot prove that a runner has no side effects.
- Reviewed the nine current adapter implementations: broker, market-data, crypto-asset, execution-cost research, fundamental/calendar, risk, statistical, technical, and validation. Their declared inputs are operator-supplied local snapshots/records; source inspection found no broker order-submission calls or network fetch calls in these adapter files.
- This is a bounded review of the current adapter implementations, not a sandbox guarantee for arbitrary future registrations. Only reviewed, trusted in-process adapters may be registered; do not load executable capability code from untrusted packets, plugins, or remote sources.
- The central result continues to set `execution_allowed=False` and `command=None`; independent review is hard-coded incomplete. The core has no EA transport or broker order interface.

**Remaining limitation:** there is no runtime sandbox or operating-system capability isolation for arbitrary Python callbacks. Production isolation requires a separately designed and tested process boundary; it must not be inferred from type annotations or the research-only interface.


## Follow-up Red Team — Gateway peer-identity boundary

**Reviewed head:** `e6c7a0c6a88fbf101c97a51b120ce0da06ae2891`.

- `windows_peer_identity.py` can query a supplied PID through Windows process/token APIs and compare the resulting SID and executable path against configured expectations. Its tests are Windows-only and were not executed on this Linux CI runner; the helper's existence is not evidence of a working named-pipe transport.
- No named-pipe server/client implementation was found in the desktop launcher or Gateway contract modules. In particular, no code was found obtaining the connecting PID through `GetNamedPipeClientProcessId` and passing that OS-returned PID into `validate_windows_peer_process`.
- `PersistentGatewayChallengeStore.issue_challenge` currently accepts `owner_sid` and `process_image_identity` as ordinary caller-provided strings. `consume_challenge` accepts those same values from its caller and compares them with the stored strings. The HMAC binds those values into the transcript, but does not establish that Windows supplied them. The current unit tests themselves supply synthetic SID and image values, which is appropriate for testing the storage primitive but not an OS identity proof.
- The process helper checks exact canonical image path and rejects reparse-point paths, but does not verify Authenticode signer identity or a trusted executable hash. A path allowlist alone does not establish publisher integrity if an attacker can replace the file at that path.
- Therefore the challenge store and frame codec remain protocol/persistence primitives only. They must not be exposed as an authenticated local Gateway until a real named-pipe host obtains the client PID from the OS, validates the process and owner, binds that result to the handshake without accepting peer-supplied identity strings, and passes adversarial Windows integration tests.
- Fail-closed status remains: the primitives return `authorization_status=NOT_AUTHORIZED` and `execution_allowed=False`; no trade permission is issued.

**Required next implementation gate:** build a Windows-only named-pipe server with restrictive pipe ACLs, OS-derived client PID acquisition, process-token SID validation, executable signer/hash policy, bounded framing, challenge/key binding, connection timeouts, and tests for PID spoofing, SID mismatch, image replacement, replay, race conditions, and disconnects. Until that exists, Gateway production readiness is **BLOCKED**.

## Follow-up CI checkpoint — Gateway boundary and current PR head

**Reviewed head:** `b9214be5ce3692f6d4a2a317da044b8931d742a2`  
**PR:** #245 — open, Draft, unmerged.  
**Scope:** hosted GitHub Actions status and source review; not a production or live-security certification.

- **Python checks — PASS.** Pull-request run `48874064281` completed successfully. Its job reports successful compilation and the listed MGX research, risk, broker-governance, journal, control-center, and integration test steps.
- **Windows engineering build — PASS.** Run `48874064138` completed the Windows launcher, update-manifest, MT5 identity HMAC, DPAPI, Windows Gateway peer-process identity, and storage ACL test steps; it also built and uploaded an **unsigned engineering artifact**. The Windows peer helper tests therefore ran on a Windows runner, but they test the helper, not an end-to-end named-pipe handshake.
- **MT5 EA source validation — PASS.** Run `48874064155` completed source validation. This is not MetaEditor compilation or MT5 terminal execution.
- **MGX Registry Tests — PASS.** Run `48874064283` completed successfully.
- **Android APK — IN PROGRESS at checkpoint.** Run `48874064149` had the debug APK build/release-variant compilation step running; the signed-release job was skipped. No signed release or physical-device test is established by this checkpoint.
- **Broker Intelligence standalone workflow — FAILED WITH ZERO JOBS.** Push run `48874054058` returned no jobs from the Jobs API. This is a workflow/check-suite anomaly, not evidence of a broker test failure; the main Python CI completed the broker governance and broker directory test steps successfully. Root cause remains unknown.

### Gateway security disposition

The current Windows runner validates the existing process-identity helper and storage ACL tests. The repository still has no demonstrated named-pipe server that obtains the connected PID from the pipe handle (for example, through `GetNamedPipeClientProcessId`) and binds that OS-derived identity to challenge issue/consume. The challenge-store API still accepts SID and image-identity strings from its caller. Consequently, the helper CI success does **not** close the Gateway production blocker.

**Required next gate:** implement and review a Windows-only local named-pipe host with restrictive local-only DACLs, OS-derived peer PID, same-process token/image checks, trusted signer or pinned-image policy, bounded framing, deadlines, and adversarial Windows integration tests for spoofing, SID mismatch, replay, replacement/race, remote access, and disconnect. Until those tests run against the actual host, keep Gateway unauthorized and read-only.

**Execution posture:** unchanged — `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`; no trade permission or live order action.

## Gateway implementation increment — OS PID binding primitive

**Code commits:** `fc2e161c30ae65f7d73215433caee43af2be2dd6` and `0e862479d26dbc0a67e297c240f372e2762d0942`, followed by test hardening in `e4477c0affc0e80c8dfaa727786d1ba4f9cc9cd0`.

- Added the Windows API declaration for `GetNamedPipeClientProcessId` and a bounded helper that reads the client PID from an already-connected server-side pipe handle.
- Added `validate_windows_named_pipe_peer`, which obtains the PID from that pipe-handle helper and passes the OS-returned PID to the existing SID/image allowlist validator. It does not accept a PID parameter from the protocol frame.
- Added platform-independent unit tests with a fake Win32 API output parameter, invalid-handle rejection, and an assertion that the peer validator receives the pipe-derived PID rather than a caller-supplied PID.
- **Verification at documentation time:** the new Python and Windows Engineering CI runs were still in progress. Do not mark these new tests passed until those exact-head runs complete.

### Deliberate remaining limits

This is an OS-PID binding primitive, **not a named-pipe server**. It assumes the caller supplies the server-side handle after a successful connection. No code yet creates the pipe, applies a restrictive DACL, enforces local-only/session policy, handles overlapped I/O deadlines, or wires this helper into a live Gateway handshake.

The existing SID/image validator still opens a process by PID and reads its primary token. The PID can theoretically exit and be reused between pipe PID retrieval and process inspection; a complete host must close this race using a defensible process/connection binding strategy and must validate the client security context from the pipe itself (for example, controlled impersonation with guaranteed revert), not merely rely on a separately supplied expected SID. Exact executable path remains weaker than signer/hash verification.

**Disposition:** the caller-provided-PID gap has a new source-level mitigation helper and regression tests, but Gateway remains `NOT_AUTHORIZED`, read-only, and production-blocked pending actual server/ACL/token/signature integration and Windows adversarial end-to-end tests.


## Gateway implementation increment — owner-only Named Pipe and impersonated identity

Code commits: bfd89d495a753632058f7ebe027333520cea6578, 956079cf0af970f17aa4a8aca93a0fab0544c863, 2867e847ceb33d6c5605fbdc8211f9e948dcdfcc, 995211b62b86f9a0ba396e0b21a07a0e270d6bf4, and a3996251cef9feded34ae4b5604ce105fe28a407.

- Added apps/control_center/desktop/windows_named_pipe_server.py with a Windows-only, single-instance Named Pipe creation primitive. The DACL is protected and grants generic access only to the configured owner SID. Pipe mode includes PIPE_REJECT_REMOTE_CLIENTS; the name is constrained to the local \\.\pipe\MGX- namespace.
- The listener uses overlapped ConnectNamedPipe and a bounded connection wait (1–120,000 ms). It exposes explicit disconnect/close lifecycle methods.
- Added client impersonation and thread-token SID extraction. The token handle is closed and RevertToSelf is attempted in finally; a revert failure is surfaced as a fatal worker-thread retirement condition.
- The peer PID is obtained from the connected server-side pipe handle. Process SID and exact canonical image-path allowlist are cross-checked. This is not yet Authenticode signer or pinned-hash verification.
- Added consume_authenticated_challenge: peer-supplied owner_sid and process_image_identity frame fields are ignored; Challenge Store receives values derived from the impersonated thread token and OS process inspection. The Challenge Store still verifies nonce/proof and consumes a challenge once.
- Added contract tests for remote-rejection mode, non-Windows fail-closed behavior, frame-identity override, and missing handshake fields. Added the new test file to the Windows engineering workflow.
- Fixed a portability defect exposed by Python CI: the named-pipe PID helper now calls ctypes.set_last_error only where that Windows-only API exists.

### Verification status and limitations

At this documentation checkpoint, the latest exact-head Python and Windows engineering workflows were still in progress. Earlier Python CI had exposed the ctypes.set_last_error portability failure; that correction is committed, but the latest run must complete before recording PASS. The separate Broker Intelligence workflow again failed with zero jobs; this is a workflow anomaly and not a test assertion result.

This increment is not yet a complete production server:
- Bounded connect wait is implemented; bounded read/write deadlines, complete framed read/write loop, cancellation-safe disconnect under every I/O race, and server accept/recreate loop remain to be implemented.
- Replay behavior is currently provided by the existing one-time Challenge Store semantics; no new live Windows pipe replay test has run.
- No end-to-end Windows integration tests yet prove remote-client rejection, unauthorized SID denial, impersonation/revert on every exception path, replay, PID reuse/race, disconnect during partial frame, or timeout cancellation.
- PID retrieval followed by process inspection still has a process-exit/PID-reuse TOCTOU window. A process handle lifetime/creation-time binding strategy remains required.
- Exact image path is weaker than signer/hash verification; file replacement and image identity race are not yet closed.
- The new Windows workflow has a step for the new contract test, but its latest run is not yet complete.

Disposition: useful source implementation increment only. Gateway remains NOT_AUTHORIZED, read-only, and production-blocked. execution_allowed remains false and no broker order path is enabled.


## Gateway increment — bounded frame transport, process pinning, executable hash and Windows integration tests

Latest implementation commits: b386d9e55d7751be8c9d937234f2aba717663b7e, 7abf6ce84e06847ec829e3bed6419a2da42a2c27, 353a0c19c4a34aad28526c5c023a8be8da73c160, 2f54e55188d9c05554e163ac513f5f9871e3ee45, 52a6a471dbcf43c12b35d8899a030f8f2098645b, e06ec83234135d113081f48cc2ce2099e089f12a, 06e5c6332a9e97fdd98d7d00eec63129e4196f97, c155bd12d97bbeb344197c574ffbe1b202f9680e, 4d37cf1a47760de4f6a3df3ee0fec51dfe0a609f, 7816efc02e3e9f8e884a70cb65f37fb493818c3c, c114aed8bcce7d3830b44f2709fb1e5a59297bc1, and 40039344bd2232290d4003ce0163600487ad0a74.

- Added exact-length overlapped ReadFile/WriteFile transport for the existing 4-byte length-prefixed JSON codec. Header/body reads and writes have independent caller-configurable deadlines; a monotonic total deadline prevents a peer from extending an operation indefinitely with partial progress. Frames are capped by configured maximum and pipe buffer size. Invalid/truncated frames and I/O errors disconnect the peer.
- Added a one-client service lifecycle helper: bounded accept, one request/response, disconnect, close and fresh pipe recreation. No connection decoder or authenticated peer state is reused.
- Added a process identity context manager that retains the OpenProcess HANDLE during peer validation and the authenticated operation, and captures the process creation FILETIME. The pipe PID is queried again after OpenProcess to detect a changed binding. This materially narrows the PID reuse race and pins the process object after handle acquisition.
- Added mandatory configured executable SHA-256 allowlisting to the authenticated path. The Challenge Store process binding is now sha256:<digest> rather than a caller-provided path string. Hash allowlist is trusted host configuration, never accepted from the client frame.
- The connected client thread token remains authoritative for SID; process primary-token SID is cross-checked. RevertToSelf is guaranteed in finally; failure is a fatal thread-retirement condition.
- Added Windows-only integration tests for real local pipe connect, frame I/O, wrong expected SID rejection, process handle/creation-time capture, executable hash check, client-supplied fake SID/PID/image fields being ignored for Challenge Store identity, single-use challenge replay rejection, connect timeout, read timeout, abrupt partial-frame disconnect, and pipe recreation.
- A compileall failure was found on commit c155bd12 (duplicate argument in serve_challenge_once) and fixed in commit 7816efc. The Windows-only integration tests were then expanded in commits c114aed8 and 40039344.

### Explicit remaining security boundaries

- Process HANDLE pinning starts immediately after the OS returns a PID, and the pipe PID is rechecked. Win32's pipe API exposes a PID rather than a process HANDLE; an extremely narrow race between the first PID query and OpenProcess cannot be mathematically eliminated by this API alone. The process creation time is captured for audit and future session binding, but the pipe protocol does not provide an independent expected creation-time value.
- SHA-256 is checked against an operator-pinned allowlist using a held Windows file HANDLE opened for read with write/delete sharing denied; reparse points and directories are rejected. This prevents replacement or mutation of the file during the hash read. It still cannot prove that the file object opened by path is byte-for-byte the exact image section originally mapped into the running process if replacement occurred before the hash handle was acquired. Stronger production binding requires a trusted install directory with restrictive ACLs and/or Authenticode/WinVerifyTrust plus file identity controls.
- Windows CI integration tests have been authored but must complete successfully on the latest head. They have not been executed on the user's own Windows host. Remote-client rejection is configured at the kernel pipe level; a remote-network client test requires a separate Windows network test environment.
- Challenge issuance must use the same OS-derived owner SID and pinned executable digest as the consuming host. No client-provided identity claim is trusted for consumption. Store returns READ_ONLY_TELEMETRY / NOT_AUTHORIZED / execution_allowed=false.
- No Windows publisher certificate trust policy has been configured; this implementation selects SHA-256 pinning instead. Rotation and secure provisioning of the trusted hash list remain operator responsibilities.

Disposition: implementation and Windows test coverage have advanced, but Gateway remains NOT_AUTHORIZED, read-only and production-blocked until latest Windows CI passes, file-handle hashing closes the executable replacement window, and the residual PID binding limitation is addressed or formally accepted by a security review. No execution route is enabled.


Follow-up correction: executable SHA-256 is now computed through a held restrictive Windows file handle (commit 3e79ff40daab700762271a33fcc8ba501f0718e5). The remaining caveat is identity between that opened file object and the already-mapped process image, not mutation during the hash read. Windows integration CI on commit 3e79ff40 passed the real pipe connect/frame/impersonation/hash/challenge/replay test, but its read-timeout test failed because the test client exited early (missing time import). The test harness was corrected in commit 2973c2d03886f7e6498f50bfb209a07eabbd3c64; rerun is pending.


## Red Team correction — impersonation scope and poisoned worker retirement

On source review of the Named Pipe server, a high-severity privilege-boundary issue was identified: the initial context-manager implementation yielded the authenticated peer while the worker thread was still impersonating the client. That meant Challenge Store access and the injected key resolver could execute under the client thread token rather than the host service identity.

Corrected on this branch:
- Commit 089ab6377000f8450deae688f15883b5735b5d45 moves the authenticated operation outside the impersonation interval. The client thread token is now used only to extract and compare the OS-authenticated SID; RevertToSelf occurs before host-side Challenge Store or key-resolver work.
- The process HANDLE remains held around the host-side operation, preserving process-object lifetime.
- Commit ff3b76f412d3af62ea4deece13689ce118f23d0b marks the server instance poisoned and closes its pipe if RevertToSelf fails; it will not recreate or accept another connection from that poisoned state.
- Commit cd2380f7be40b2446d89a07edaad93742f5b8159 adds a Windows integration assertion that OpenThreadToken reports ERROR_NO_TOKEN inside the host-side operation.

Verification state at documentation time: CI for the correction commits is pending/in progress. These are source changes, not yet verified by a completed latest-head Windows run.

Red Team note: the process PID acquisition still has a small query-to-OpenProcess window because the Windows named-pipe API reports a PID rather than a process HANDLE. The process handle pins identity after acquisition and the pipe PID is rechecked, but this is not a mathematical elimination of the initial race. The file hash handle protects the file during hashing, but does not independently prove the hashed file object was the exact image section originally mapped into the running process.

## Gateway Red Team follow-up — CI failure repair and remaining identity gates

- The Windows run for dba0c5064b0dfacb5568d01975d5247d163315fb failed only at the assertion text in the real Windows pipe integration test: implementation rejected the mismatched primary process-token SID as pipe_process_token_sid_mismatch, while the test expected a different error substring. The assertion now checks the stable sid_mismatch contract (commit d4fe13e65a1a60ef9af74c27ecb0cb5b1c18941e).
- Added a Windows-only process-exit-during-binding test (commit 44ccc767136ea571209a478becd492897505dea7). It connects a short-lived child process, waits for its exit, then requires peer authentication to fail closed. This exercises the stale-PID/terminated-peer case; it does not mathematically eliminate PID reuse between GetNamedPipeClientProcessId and OpenProcess.
- The Challenge Store already has a two-thread concurrent-consumption test requiring exactly one ACCEPTED result, one REJECTED result, and final CONSUMED state (mgx/tests/test_gateway_challenge_store.py::test_concurrent_consumption_has_exactly_one_winner). Its implementation serializes the consume path with SQLite BEGIN IMMEDIATE and conditionally updates only rows still in ISSUED state.
- Windows storage ACL coverage exists in apps/control_center/tests/test_windows_storage_acl.py: exact protected DACL is read back from an open handle, allowing only the current owner SID and SYSTEM, and reparse points are rejected. The DPAPI wrapper uses CurrentUser scope, not LocalMachine. These tests are Windows-runner checks, not a user-device deployment test.
- Executable admission currently uses a trusted configured SHA-256 allowlist and hashes bytes through a restrictive held file handle. Authenticode/WinVerifyTrust publisher validation is NOT implemented and no publisher certificate allowlist is configured. Do not describe the current policy as Authenticode-verified. A future publisher policy must validate the full trust chain, code-signing EKU, timestamp/revocation policy, signer identity/publisher allowlist, and reject unsigned/invalid signatures; the hash pin remains the only implemented admission mechanism.
- The hash handle prevents writes/deletes while hashing, but does not prove that the opened file object is exactly the image section mapped into the running peer. A protected install directory, trusted installer, image-section/file identity binding, and independent review remain required.
- Current latest-head CI at the time of this note is running for 44ccc767136ea571209a478becd492897505dea7; no green Windows result is claimed until that exact head completes.


## Final TruthMode / Red Team / ELI10 audit — Windows Gateway checkpoint

**Audited branch head:** cb3f359c2ebdbd5e93196783e042c3f25b7df628  
**PR:** #245 — open, Draft, unmerged.  
**Audit type:** source review plus hosted CI status inspection; not a production penetration test.

### Exact-head CI evidence

- Python checks run 48879746407: **SUCCESS**. All listed MGX, broker governance, risk, journal, control-center, adapter, chart geometry, event intelligence, account-survival, and EA source-safety steps completed successfully.
- MGX Registry run 48879746633: **SUCCESS**.
- MT5 EA source validation run 48879746464: **SUCCESS**. The workflow parsed the local MetaEditor script and validated source safety; it explicitly packages reviewed source, not a compiled EX5. This is not a MetaEditor terminal compile or broker test.
- Windows engineering run 48879746401: **IN PROGRESS** at the desktop executable build step when inspected. The preceding Windows steps for DPAPI, peer process identity, Named Pipe Gateway security boundary, and storage ACL all reported **SUCCESS**. Artifact checksum verification and upload had not yet run. This is not a green completed Windows workflow.
- Android run 48879746451: debug APK build/ release-variant compilation was **IN PROGRESS** at inspection; signed-release job was **SKIPPED**. No signed APK or physical Android-device test is established.
- The separate Broker Intelligence workflow's earlier zero-job failure is not an assertion failure in the Python checks; the exact-head Python workflow includes successful broker governance and broker directory tests.

### Source-level security findings

1. **Pipe identity path:** the server obtains the peer PID from the connected server-side pipe handle, opens and holds a process HANDLE, captures process creation time, re-queries the pipe PID, compares the process primary-token SID, and independently impersonates the pipe client to compare the thread-token SID. Host-side Challenge Store and key-resolver work occurs only after RevertToSelf.
2. **Impersonation failure:** if RevertToSelf fails, the worker is poisoned, the pipe is closed, and that worker must not recreate or accept another connection.
3. **Executable admission:** both an exact canonical path allowlist and a configured SHA-256 allowlist are required. The digest is computed through a held file handle that denies write/delete sharing and rejects reparse points/directories. Client frame identity fields are ignored.
4. **Authenticode:** NOT IMPLEMENTED. No WinVerifyTrust publisher allowlist, code-signing EKU check, trust-chain policy, timestamp policy, or revocation policy exists. SHA-256 pinning is the only implemented admission mechanism.
5. **Loaded-image binding:** NOT PROVEN. Hashing the path-opened file object does not establish that it is the exact file object backing the already-mapped process image. A trusted protected installation root and native image-section/file identity verification are still needed.
6. **PID reuse:** residual TOCTOU remains between the first pipe PID query and OpenProcess. Holding the process HANDLE and re-querying the pipe PID narrows the risk but does not mathematically eliminate the initial window.
7. **Challenge replay:** the SQLite consume transaction uses BEGIN IMMEDIATE and state-conditional consumption. The concurrent test requires exactly one accepted consumer, one rejected consumer, and final CONSUMED state. The latest exact-head Python workflow passed its test suite.
8. **Storage ACL:** the helper applies and verifies a protected DACL for the current user and SYSTEM on an already-existing local file/directory, rejects reparse components, and reads back the DACL through the open handle. This is not proof of a deployed service-account ACL.
9. **Service privilege and key separation:** not production-verified. DPAPI uses CurrentUser scope, and the repository does not establish a deployed non-interactive service identity, restricted service token, privilege-removal policy, or independently provisioned key boundary. The owner-only pipe ACL does not by itself prove the service process is least-privileged.
10. **Remote-client rejection:** PIPE_REJECT_REMOTE_CLIENTS is configured, but a separate networked Windows-client rejection test has not been demonstrated.
11. **Cancellation/recovery:** CancelIoEx is called before disconnect/close and a Windows pending-read close test exists. The exact-head Windows run has not yet completed, so the complete test set is not yet certified.
12. **Authority:** Gateway remains NOT_AUTHORIZED and read-only. No challenge result grants trading permission. The orchestrator remains execution_allowed=false and command=None; EA execution build remains disabled.

### ELI10 conclusion

The Gateway now checks the identity card presented by Windows rather than trusting identity text supplied by the client. It also checks the executable hash and consumes each challenge only once. But it still cannot prove the signed publisher and the exact loaded program image, and its service-account privilege boundary has not been proven. Those are security gates, not paperwork; do not turn on the Gateway for trading until they are resolved.

### Disposition

**Status: IMPLEMENTATION ADVANCED / SECURITY REVIEW REQUIRED / NOT AUTHORIZED.**

Do not merge PR #245, publish a release, deploy a service, enable EA execution, or connect a live broker on the strength of this checkpoint. The remaining items requiring trusted operator input or a separate Windows deployment/test environment are: approved publisher certificate identity, protected installation/service account design, loaded-image identity strategy, remote-client test environment, and final Windows CI completion.

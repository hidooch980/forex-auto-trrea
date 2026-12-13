# MGX Mobile — Implementation Status

- Status date: 2026-12-10
- Architecture decision: `docs/MGX_MOBILE_ARCHITECTURE_DECISION.md`
- Canonical product: MGX
- Android companion: MGX Mobile
- Current Android baseline: `0.1.0`
- MGX contract version displayed by the app: `1.0`

## Implemented in source

- Replaced the legacy remote-WebView shell with a native Kotlin + Jetpack Compose application shell.
- Set Android application identity to `com.molido.mgxmobile`; no prior GitHub Release was present at the time of this migration.
- Added navigation surfaces for Home, Accounts, Market, Councils, Risk, and Reports.
- Added explicit disconnected/empty states. The app does not invent prices, broker/account status, risk values, or council outputs.
- No live MGX Gateway/API channel or broker-data connection exists. Android network permission is limited to the signed GitHub Release updater; the app has no trading command surface.
- Added display of app version and MGX contract version.
- Android CI now builds the debug APK and runs `:app:testDebugUnitTest`.
- Windows engineering CI now discovers all Control Center tests, including signed update manifest tests.

## Verified / pending

| Item | Status |
|---|---|
| Architecture decision committed | VERIFIED |
| Native Compose source committed | SOURCE IMPLEMENTED |
| Mobile order submission path | NOT PRESENT IN INITIAL APP |
| Gateway / authenticated account connection | NOT IMPLEMENTED |
| QR pairing backend (one-time code, read-only device tokens, status API) | SOURCE IMPLEMENTED (phase 1, see `docs/MGX_MOBILE_QR_PAIRING_DESIGN.md`); LAN TLS listener, EA status export and Android scan screens NOT IMPLEMENTED |
| Shared contract serialization / compatibility tests | NOT IMPLEMENTED |
| Android unit test execution | PASS — GitHub Actions run `48583272139` |
| Android debug APK build | PASS — GitHub Actions run `48583272139` |
| Windows EXE build | PASS — engineering build run `48583272097`; not runtime tested |
| Signed Android release APK | NOT RUN; no release tag or owner-approved release |
| Android device installation / runtime test | NOT RUN |
| Push notifications / biometric owner approval | NOT IMPLEMENTED |
| Encrypted offline cache | NOT IMPLEMENTED |
| MetaEditor / MT5 compile and runtime | NOT RUN |

## Security and product constraints

- MGX Central Core remains the only decision authority.
- Android is a monitoring/research companion, not a second decision engine.
- No Gateway, server, broker credentials, or external paid service was provisioned.
- No live or demo orders are permitted.
- Windows/EA execution locks remain closed:
  - `MGX_EXECUTION_BUILD_ENABLED=false`
  - `InpStartEnabled=false`
  - `InpAllowNewEntries=false`
  - `execution_allowed=false`
- Do not create a release tag, publish an APK, or configure release signing secrets without explicit owner approval.
- A CI debug APK, if produced, is an unsigned engineering artifact and is not a production release.

## Next engineering gates

1. Confirm Android build and unit-test CI result; fix any compile or dependency failures.
2. Add automated source/manifest tests proving the mobile build has no broker-order capability and no unauthenticated network endpoint.
3. Define shared MGX data contracts for status, account summaries, evidence, risk, and freshness before building the Gateway.
4. Threat-model and implement the secure Gateway only after deployment constraints and owner approval are explicit.
5. Add encrypted local cache with provenance and stale-state behavior.
6. Perform Android device validation and security review before considering release signing.


## CI evidence update — 2026-12-10

Latest checked PR head at this update: `46912c0ad61559845445b43fc41f4abc738be0c6`.

- Android debug APK build: **PASS** in GitHub Actions run `48573269442`. The workflow also generated and validated a candidate SHA-256 Gradle dependency verification metadata file. The APK is an unsigned-for-release debug build (Android debug signing only), not a production release.
- Windows engineering build: **PASS** in GitHub Actions run `48573268889`. The output is an unsigned engineering EXE with `BUILD_INFO.txt` and SHA-256 checksums. This is a build result, not a runtime/device installation test and not a complete MetaTrader replacement.
- Desktop launcher tests: 5 passed.
- Signed update manifest tests: 15 passed, including signature-before-status validation, SemVer prerelease ordering, channel pinning, and HTTPS host/redirect boundary validation.
- Main Python checks on the latest head: PASS. The complete run includes MGX tests, source safety, and Control Center checks; Control Center output was 74 passed and 15 skipped.
- Registry, broker-intelligence, and MT5 source-validation checks: PASS on the latest checked head.
- Signed Android release job: skipped as intended; no release tag or owner-authorized signing setup exists.
- Android device install/runtime test: NOT RUN.
- MetaEditor/MT5 compile, EA runtime, and Strategy Tester: NOT RUN.

## Updater security hardening

The updater now:
- Uses SemVer precedence for numeric and nonnumeric prerelease identifiers.
- Verifies the Ed25519 signature before returning any status based on version or recovery fields.
- Supports an explicit expected release channel.
- Restricts manifest URLs and redirects to approved HTTPS GitHub hosts.
- Restricts artifact URLs to approved HTTPS hosts, port 443/default, no URL credentials, and no fragment.
- Rejects malformed numeric prerelease identifiers with leading zeroes.

The Windows source now includes a size-bounded HTTPS artifact downloader, SHA-256 verification, atomic staging, refusal to overwrite staged files, owner confirmation, backup-before-replacement and a local backend health gate with rollback. These paths have source-level security tests, but no end-to-end Windows update/rollback runtime test has been performed. The stable channel remains inactive until owner-managed signing keys and release configuration are provisioned.

## Engineering artifacts

The CI artifacts are available in the corresponding GitHub Actions runs for 14 days. The copies provided in the current ChatGPT conversation are engineering/debug builds only; do not treat them as production releases.


## Shared MGX contract registry — 2026-12-10

- Added `mgx/contracts/registry.json` as the canonical registry for contract family `MGX_SHARED_CONTRACTS`, version `1.0`.
- Registered the six existing MT5 interchange schemas and declared the roles of MGX Core, Meta_MGX_5, MGX Mobile and the MT5 EA.
- Android Gradle now reads `MGX_CONTRACT_VERSION` from the shared registry; Android CI triggers on shared contract changes.
- Windows build rejects a desktop `version.json` contract version that differs from the shared registry.
- Python cross-platform compatibility tests compare all six schema versions, desktop metadata, Android Gradle configuration and registry consumer declarations.
- MT5 source-verification bundle now includes the registry and its compatibility policy document.
- Documented the critical distinction: registry/version alignment is not proof of end-to-end connectivity. Existing EA CSV records do not yet serialize the registry version; secure desktop/mobile Gateway, typed event envelopes, replay protection and remaining CSV/JSONL reader bridges are still outstanding.
- CI on the registry integration head `e470b0151b1de0d6aaae200722102b183ce6d91c`: registry tests PASS; Android debug build and Windows engineering build were still running at last check.
- The first Python check exposed one stale hard-coded Android test expectation. It was updated to assert shared-registry consumption. A subsequent Python run is pending; no PASS claim is made for that corrected test until its workflow completes.


## Shared message envelope V1 — schema-only milestone (2026-12-10)

- Added `mgx/contracts/message_envelope_v1.schema.json` and registered it for MGX Core, Meta_MGX_5, MGX Mobile and the MT5 EA.
- Envelope covers informational message classes only: market telemetry/evidence, research output, risk state, decision proposal, owner-approval request metadata, health and audit. It does not define an executable order message.
- Trust defaults are deliberately fixed to `UNVERIFIED` authentication, `UNVERIFIED` integrity and `NOT_AUTHORIZED` authorization. This schema cannot be used as proof of identity or permission.
- Required metadata includes broker/server ID, opaque keyed account fingerprint, terminal instance ID, UTC timestamps, expiry, sequence, correlation UUID and idempotency key. Raw account credentials and raw login are not fields.
- Runtime enforcement still needs to check expiry ordering/lifetime, clock skew, sequence monotonicity, duplicate idempotency, exact account/terminal binding and authenticated sender identity. JSON Schema alone does not provide these controls.
- No network/file transport, sender, receiver, authenticated Gateway, runtime validator or command bridge was implemented. This is a shared wire-format definition only.
- Added CI assertions to prohibit execution message types and require the unverified/not-authorized trust defaults. Fresh workflow on head `4a88af1b7397cfba4edd5de35972e5c79d3a32f2` was queued at the time of this update; no PASS claim is made for this latest change until the run completes.
- Trading locks remain disabled; no MetaEditor compilation, MT5 runtime, Strategy Tester, broker demo, or production deployment is claimed.


## Core-side envelope validation — implementation milestone (2026-12-10)

- Added `mgx/contracts/message_envelope.py` with `validate_untrusted_envelope`.
- Validator rejects unsupported versions/types, unknown fields, malformed UUIDs, invalid account fingerprints, wrong account or terminal identity, wrong receiver, expired/stale/future messages, excessive TTL, malformed sequence/idempotency metadata and any trust escalation.
- The validator returns structurally valid messages with trust unchanged as UNVERIFIED / NOT_AUTHORIZED. It does not authenticate, verify signatures, authorize owner requests, persist sequence/idempotency state, or prevent replay across restarts.
- Added unit tests for valid untrusted envelopes, account/terminal mismatch, expiry/freshness/TTL, execution-type rejection, trust escalation and wrong receiver.
- Latest Python checks and Windows engineering build for head `fb636340cf3f8f9b4e0c12626193cda501e593d5` were queued at last inspection. No test/build PASS is claimed for this head yet.


## Persistent message replay guard — implementation (2026-12-10)

- Added `mgx/contracts/envelope_replay_store.py`: SQLite-backed, single-host persistent ledger for consumed message IDs, idempotency keys and per-endpoint/account/terminal monotonic sequence state.
- Uses an atomic `BEGIN IMMEDIATE` transaction, unique message/idempotency constraints, WAL and FULL synchronous mode. A process/store restart retains replay state.
- Sequence scope binds receiver component/instance, producer component/instance, keyed account fingerprint and terminal instance.
- Added tests for duplicate message, duplicate idempotency, non-monotonic sequence, restart persistence and in-memory-store rejection.
- Corrected the prior expired-envelope test fixture after CI reported that the fixture itself had expiry earlier than issue time. The fixture now has a valid issue/expiry order while still being expired at validation time.
- Latest PR head: `fcc8b1eb9337fa659fcabef7e9fdda4c83969678`. Python checks, Windows engineering build, registry, broker-intelligence, EA source validation and Android APK workflows were queued at last inspection; no PASS claim is made for this head yet.
- This remains local single-host replay protection only. It does not provide cryptographic authentication, tamper-proof storage, distributed replay protection, secure transport, owner authorization or execution permission.

## APK signing and release versioning — source implementation (2026-12-10)

- Added `android/version.properties` as the single Android app-version source: `versionName=0.1.0`, `versionCode=1`. Every published APK must increment versionCode; the release tag must exactly match `v<versionName>`.
- Android Gradle now reads these values directly and wires the Release build type to an environment-provided signing configuration. Release validation fails when the keystore or credentials are absent; debug builds do not need release secrets.
- The release workflow accepts only annotated `vMAJOR.MINOR.PATCH` tags pointing to commits reachable from `main`, and requires exact agreement with `android/version.properties`.
- Signing uses the protected GitHub Environment `mgx-production-release` and requires:
  - Secret `MGX_RELEASE_KEYSTORE_BASE64`
  - Secret `MGX_RELEASE_KEYSTORE_PASSWORD`
  - Secret `MGX_RELEASE_KEY_ALIAS`
  - Secret `MGX_RELEASE_KEY_PASSWORD`
  - Environment variable `MGX_RELEASE_CERT_SHA256` (expected signing-certificate SHA-256 fingerprint)
- CI verifies the APK signature and pinned certificate fingerprint before publishing a version-named `MGX-Mobile-vX.Y.Z.apk`, SHA-256 checksum and release provenance record.
- No keystore/private key has been generated, uploaded or configured; no signing secret was added; no release tag was created; no APK was published. These require owner-controlled key generation, secure offline backup and explicit release approval.
- The signed-release pipeline is configured in source but remains unverified until the owner provisions the protected environment and a release tag is deliberately created. The current debug APK remains debug-signed and is not a production APK.


## Automatic update implementation — 2026-12-10

### Android
- Added `UpdateManager.kt` and an update action in the mobile UI. Stable update checks run once on app launch and can also be requested manually, but only when a pinned RSA public key is embedded in the build.
- The client fetches `mobile-stable.json` from the latest GitHub Release, verifies the RSA-SHA256 signature, exact package ID, stable channel, monotonic versionCode, minimum supported versionCode, shared MGX contract version, allowed HTTPS redirects and APK SHA-256.
- APK download is size-bounded and staged in app cache. Android PackageInstaller receives the verified APK; Android's own system confirmation is required. The OS enforces package signing-certificate continuity.
- Added a release manifest generator and workflow integration. The workflow verifies that the configured public key matches the private signing key before publishing the manifest.
- Debug builds without the release public key keep the update action disabled.

### Windows
- Added a verified artifact downloader with HTTPS host/redirect allowlists, size bounds, SHA-256 verification, atomic staging and refusal to overwrite an existing staged file.
- The frozen desktop app checks the stable GitHub Release manifest on startup, requires an embedded Ed25519 public key and owner confirmation, then stages the EXE.
- Added a replacement helper that backs up the old EXE, waits for process exit, launches the new version, waits for the local backend health gate and restores the backup if startup fails.
- Added a Windows stable-release workflow and Ed25519 manifest generator. The release key pair is checked for consistency before publishing.

### Not yet activated / verified
- No update signing private keys or public-key variables have been provisioned; no production signing secrets have been configured.
- Desktop channel remains `preview`; Android updater key is blank in ordinary/debug builds. Automatic checks therefore remain inactive until owner-managed key provisioning and a stable release.
- No stable tag was created and no release was published.
- Windows Authenticode signing and a conventional MSI/MSIX installer are not implemented. The current desktop updater replaces a writable per-user EXE; protected install directories fail closed.
- Android system installation approval is still required; silent installation is intentionally not attempted.
- Android device update/rollback test and Windows end-to-end update/rollback test have not been run. CI must complete on the latest PR head before these source changes are considered validated.


## Latest PR CI verification — 2026-12-10

Checked PR #245 head: `343fd559656bd61533df554d3539b8257bd69229`.

- Android debug APK build and `:app:testDebugUnitTest`: **PASS** — Actions run `48583272139`.
- Gradle dependency verification metadata generation and validation: **PASS** in the same run.
- Both engineering artifacts were uploaded successfully; Android signed-release job was **SKIPPED** as intended because this was a pull-request run.
- Windows engineering EXE build and checksum verification: **PASS** — run `48583272097`; this is not an installation or runtime test.
- Python checks: **PASS** — run `48583272106`.
- MGX MT5 EA Source Validation: **PASS** — run `48583272082`.
- MGX Broker Intelligence Tests: **PASS** — run `48583272307`.
- MGX Registry Tests: **PASS** — run `48583272373`.
- Android updater source includes pinned-key RSA-SHA256 manifest verification, package/channel/version/contract checks, HTTPS redirect allowlists, bounded APK download, SHA-256 validation and Android PackageInstaller handoff. Android OS/user confirmation is required.
- Neither Android nor Windows updater has been tested end-to-end on a physical device/computer. Signing keys remain unprovisioned; no stable release was created or published.
- PR #245 remains **OPEN / DRAFT / UNMERGED**. No execution lock or trading permission was changed.

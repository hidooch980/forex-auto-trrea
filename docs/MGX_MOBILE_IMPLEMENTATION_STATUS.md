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
- Removed the app's network permission and all mobile HTTP/API calls. There is no live data channel and no trading command surface.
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
| Shared contract serialization / compatibility tests | NOT IMPLEMENTED |
| Android unit test execution | CI IN PROGRESS at last inspection |
| Android debug APK build | CI IN PROGRESS at last inspection |
| Windows EXE build | CI IN PROGRESS at last inspection |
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

It still does not download, hash-check, stage, install, or roll back executable artifacts. Automatic installation remains disabled until a separately reviewed signed release pipeline and owner-controlled signing key are provisioned.

## Engineering artifacts

The CI artifacts are available in the corresponding GitHub Actions runs for 14 days. The copies provided in the current ChatGPT conversation are engineering/debug builds only; do not treat them as production releases.

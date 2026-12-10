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

# Forex AI Android APK

Native Android WebView shell for the Forex AI control center. The app asks for the HTTPS URL of the deployed control center and opens its authenticated /app workspace. It does not contain broker credentials.

## Build

GitHub Actions builds a debug APK when Android sources or the Android workflow change on the main branch or in a pull request. A signed release requires a stable annotated SemVer tag (`vMAJOR.MINOR.PATCH`) whose commit is reachable from `main`, plus the protected `mgx-production-release` environment.

## Release signing

Create one Android release keystore locally. Configure these secrets only inside the protected GitHub Actions environment named `mgx-production-release`:

- `MGX_RELEASE_KEYSTORE_BASE64`
- `MGX_RELEASE_KEYSTORE_PASSWORD`
- `MGX_RELEASE_KEY_ALIAS`
- `MGX_RELEASE_KEY_PASSWORD`

Also configure the environment variable `MGX_RELEASE_CERT_SHA256` to the expected signing certificate SHA-256 fingerprint. The workflow compares the built APK signer fingerprint with this value before publication. Configure required environment reviewers and restrict who can create stable `v*` release tags. These repository settings must be independently verified before release; source code alone cannot enforce settings that have not been configured.

Never commit the keystore or print secrets in logs. Keep a secure offline backup: losing the signing key prevents in-place updates signed with that key. Rotating it requires Android's supported signing-key upgrade process or a new application ID.

The release workflow refuses to publish a release APK if signing secrets or the certificate fingerprint are missing or invalid. It verifies the official Gradle 8.9 binary distribution SHA-256 before executing Gradle. Android's package installer verifies that an update is signed by the same certificate as the installed app. The app updater downloads the official GitHub Release asset and leaves final installation to Android.

## Update behavior

The app checks the latest GitHub Release on launch and on demand. It offers the user an update when the release version is newer, downloads forex-ai-release.apk, then asks Android to install it. Android may require the user to allow installs from this app. This is a user-approved APK update, not silent background installation.

## Website hosting

Set the deployed website HTTPS URL on first launch. The repository currently has no approved hosting/runtime endpoint; without an independently deployed HTTPS control center, the APK can be built but cannot display a live remote dashboard. No hosting or paid service is provisioned by this repository. The WebView rejects cleartext HTTP and external domains open in the browser.

## Safety

Live trading stays disabled. This Android client does not execute trades or store MT5 passwords.

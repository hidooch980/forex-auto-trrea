# Meta MGX 5 versioning and signed updates

## Version policy
- Product version uses MAJOR.MINOR.PATCH with an optional prerelease suffix.
- 0.x is pre-stable; stable 1.0.0 requires owner acceptance and release gates.
- Contract versions are independent from application versions. Breaking IPC/EA contract changes increment the contract major version and require compatibility tests.
- Each build is identified by product version, Git commit SHA, workflow run, and SHA-256.

## Update safety
- Update metadata must be HTTPS JSON and carry an Ed25519 signature.
- The signature covers every manifest field except signature, serialized as sorted compact ASCII JSON.
- Only GitHub release artifact hosts are accepted by the current verifier.
- Artifact SHA-256 is checked against the signed manifest before any future installer handoff.
- Unknown fields, unsupported channels, invalid versions, missing trust keys, stale minimum-version constraints, and invalid signatures fail closed.
- User data, credentials, terminal profiles, and MGX journals remain outside the application installation directory.
- Updates must be staged, verified, backed up, and explicitly approved before installation. Rollback restores the prior application version without rolling back user data.
- No silent forced update, downgrade, or restart is permitted.

## Current implementation boundary
The signed manifest verifier and HTTPS manifest fetcher are implemented with tests. The release signing key is not configured, no signed release manifest is published, and the updater does not download or install executables yet. Automatic installation remains disabled until owner-controlled signing-key provisioning, artifact download verification, installer/rollback integration, and Windows end-to-end tests are complete.

## Release channels
- preview: engineering builds; never auto-install.
- stable: owner-approved release candidates only.

## Automatic update implementation

### Windows desktop

- The frozen desktop app checks the stable channel on startup when a pinned Ed25519 public key is embedded in `version.json`.
- The stable manifest is fetched from the latest GitHub Release asset `desktop-stable.json`; HTTPS redirects are restricted to GitHub release hosts.
- The manifest signature is verified before version, URL, minimum-version or recovery fields are trusted. The executable is downloaded into a version-scoped staging directory and SHA-256 checked before it is eligible for handoff.
- Installation requires an explicit owner confirmation. A PowerShell helper waits for the old process to exit, backs up the current EXE, replaces it, starts the new build and waits for the new app to pass its local backend health gate. If startup fails, the previous EXE is restored and restarted. User data remains in `%LOCALAPPDATA%\\Meta_MGX_5`.
- This is a per-user EXE replacement flow; it does not yet provide an MSI/MSIX installer or Authenticode certificate signing. Protected install directories that are not writable fail closed and require a separately approved installer/elevation path.

### Android companion

- MGX Mobile checks the stable GitHub Release manifest once on app launch when the pinned RSA public key is present. The owner can also trigger a manual check.
- The RSA-signed `mobile-stable.json` manifest binds package identity, version name/code, minimum supported version code, MGX contract version, APK URL and SHA-256.
- HTTPS redirects are restricted to GitHub release hosts. APK size is bounded and SHA-256 verified before handing it to Android PackageInstaller.
- Android verifies package signing-certificate continuity during installation. Android still displays its system install confirmation; the app cannot silently replace itself. If the user has not authorized installs from MGX Mobile, Android settings must be enabled first.
- The mobile updater is not a periodic background service; it checks on launch and on explicit user request.

### Release workflow and key custody

- Android and Windows signed release workflows share an annotated `vMAJOR.MINOR.PATCH` tag and serialize publishing so both products' manifest assets can be attached to the same GitHub Release.
- Android update-manifest signing uses protected secret `MGX_MOBILE_UPDATE_SIGNING_KEY_PEM_B64` and public variable `MGX_UPDATE_PUBLIC_KEY_PEM`. CI compares the derived public key with the configured public key before signing.
- Windows update-manifest signing uses protected secret `MGX_DESKTOP_UPDATE_PRIVATE_KEY_B64` (32-byte Ed25519 seed) and public variable `MGX_DESKTOP_UPDATE_PUBLIC_KEY_B64`; CI rejects a mismatched key pair.
- The existing Android APK signing keystore and certificate fingerprint remain separate from the update-manifest signing key.
- No private keys, public-key variables, release secrets, stable tag, or public release were created/configured in this work. The current Android app key is blank and the desktop channel remains `preview`; therefore updater checks and public releases remain disabled until the owner provisions keys and intentionally promotes versions to `stable`.
- Release workflows require the tagged commit to be reachable from `main`; a Draft PR branch cannot publish a production release.

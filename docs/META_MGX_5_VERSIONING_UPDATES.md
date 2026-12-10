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

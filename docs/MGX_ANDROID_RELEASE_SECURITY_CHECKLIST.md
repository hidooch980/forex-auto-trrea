# MGX Android release security checklist

This checklist is a precondition for any signed Android release.

## Required GitHub repository configuration

- [ ] Create GitHub Environment `mgx-production-release`.
- [ ] Add at least one independent required reviewer / deployment protection rule.
- [ ] Add only these four secrets to that environment (not repository-level secrets):
  - `MGX_RELEASE_KEYSTORE_BASE64`
  - `MGX_RELEASE_KEYSTORE_PASSWORD`
  - `MGX_RELEASE_KEY_ALIAS`
  - `MGX_RELEASE_KEY_PASSWORD`
- [ ] Add environment variable `MGX_RELEASE_CERT_SHA256` containing the expected signing certificate SHA-256 fingerprint (64 hex characters).
- [ ] Add environment secret `MGX_MOBILE_UPDATE_SIGNING_KEY_PEM_B64` (base64-encoded RSA-3072 private key PEM); keep it environment-scoped and never commit or paste it into chat.
- [ ] Add environment variable `MGX_UPDATE_PUBLIC_KEY_PEM` containing the matching public key PEM. Confirm the public key corresponds to the private key before release.
- [ ] Restrict creation and update of `v*` tags to authorized release maintainers using repository rulesets.
- [ ] Require review and successful CI before changes reach `main`.
- [ ] Verify these settings through repository settings / API before the first release.

## Workflow-enforced controls

- [x] Gradle 8.9 binary distribution is SHA-256 verified against the official published checksum before execution.
- [x] CI generates a candidate Gradle dependency verification metadata artifact for review.
- [ ] Commit the reviewed metadata and enforce `--dependency-verification=strict` for debug and signed-release builds.

- [x] Debug build job has `contents: read` only.
- [x] Signed release job has write permission only within the tag-push job.
- [x] Signed release requires annotated SemVer-like tag.
- [x] Tag commit must be reachable from `origin/main`.
- [x] Checkout credentials are not persisted.
- [x] Actions are pinned to immutable full commit SHAs.
- [x] Signing secrets use environment-specific names and are not written to `GITHUB_ENV`.
- [x] Temporary signing keystore is removed in an always-run cleanup step.
- [x] Signed APK is verified with `apksigner`; its certificate SHA-256 must match `MGX_RELEASE_CERT_SHA256` before publication.

## Release state

Signed release remains blocked until every repository configuration item above is verified. Source code cannot enforce or prove GitHub Environment reviewer policy or tag-creation permissions by itself.

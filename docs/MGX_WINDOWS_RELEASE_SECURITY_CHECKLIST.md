# MGX Windows release security checklist

This checklist documents the exact settings consumed by `.github/workflows/meta-mgx-5-windows-release.yml`.
Do not store signing material in source files, commits, chat, or ordinary repository variables.

## GitHub Environment

- [ ] Create or verify GitHub Environment `mgx-production-release`.
- [ ] Require at least one independent reviewer / deployment protection rule.
- [ ] Restrict creation and update of `v*` tags to authorized release maintainers.
- [ ] Verify environment protections and tag rules through GitHub settings/API before release.

## Environment secrets

- [ ] `MGX_WINDOWS_CODESIGN_PFX_BASE64` — base64-encoded Authenticode PFX.
- [ ] `MGX_WINDOWS_CODESIGN_PFX_PASSWORD` — PFX password.
- [ ] `MGX_DESKTOP_UPDATE_PRIVATE_KEY_B64` — base64-encoded raw 32-byte Ed25519 update private key.

## Environment variables

- [ ] `MGX_WINDOWS_CODESIGN_CERT_SHA256` — expected Authenticode certificate SHA-256 fingerprint (64 hex characters; separators are normalized by the workflow).
- [ ] `MGX_DESKTOP_UPDATE_PUBLIC_KEY_B64` — base64-encoded public key matching the Ed25519 private key.

## Release gates

- [ ] Release tag is annotated and follows `vMAJOR.MINOR.PATCH`.
- [ ] Tagged commit is reachable from `origin/main`.
- [ ] Desktop `version.json` channel is `stable` and version matches the tag.
- [ ] Windows executable is Authenticode-signed and verified by `signtool`.
- [ ] Signer certificate fingerprint matches `MGX_WINDOWS_CODESIGN_CERT_SHA256`.
- [ ] Signed update manifest verifies against the configured public key.
- [ ] Published EXE, manifest, checksum, and build metadata are reviewed.

## Important boundaries

The Windows engineering workflow produces an unsigned CI artifact; it is not a signed production release.
The signed release workflow only runs for a qualifying tag push and is subject to Environment protection.
Never generate or disclose production signing keys in chat. The owner must securely retain and back up the private keys.

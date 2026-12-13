# MGX Windows Gateway Storage and ACL Acceptance

**Status:** Security acceptance specification only — not implemented or runtime-verified.
**Scope:** Owner-scoped persistence for the future read-only local Gateway in Meta MGX 5.
**Authority:** This document grants no Gateway, Core, account, or trading authority.

## Security boundary

DPAPI `CurrentUser` protects the confidentiality of a key blob for the Windows user context. It does **not** create a restrictive filesystem ACL, prove who can replace the blob, prevent path substitution, or establish that a named-pipe peer is trusted. The existing DPAPI wrapper deliberately does not persist keys. Do not treat a successful DPAPI round-trip as storage acceptance.

The existing peer identity verifier obtains a process PID, token SID, and image path from Windows APIs. Its successful self-process test is not a substitute for an owner-only storage DACL or protection against a same-user compromised process.

## Required storage layout

- Store only an opaque DPAPI-protected key blob and non-secret version metadata.
- Never store plaintext key material, raw account login, passwords, investor passwords, or broker credentials.
- Keep the storage directory under the current user's local profile, on a local fixed volume. Reject UNC/network paths, device paths, alternate data streams, reparse points, and unexpected path redirection.
- Do not use a repository, working tree, temporary directory, shared application-data directory, or downloadable artifact location for production key storage.
- Do not create or provision a production key automatically. Pairing must consume owner-provided key material through a separately reviewed provisioning flow.

## DACL acceptance requirements

Before any key blob is read or written, the implementation must query and verify the effective security descriptor using Windows security APIs; string inspection of an `icacls` display is not sufficient.

The protected DACL must:
1. Be protected from inherited ACEs.
2. Grant the paired owner SID the minimum required file/directory rights.
3. Grant SYSTEM only the minimum required maintenance rights if the design requires it.
4. Contain no write, delete, ownership, or DACL-modification rights for broad principals such as Everyone, Users, Authenticated Users, or Interactive.
5. Reject unexpected ACEs, deny/allow ambiguity, owner mismatch, null DACL, unprotected DACL, and any descriptor that cannot be read back and verified.
6. Apply directory and file ACLs independently; a secure file DACL does not compensate for a replaceable parent directory.
7. Re-verify the descriptor after creation, replacement, rotation, and recovery.

No fallback to permissive ACLs is allowed. Any verification failure must prevent key use and leave the Gateway unavailable.

## Path and atomic-write requirements

- Open paths using handle-based Windows APIs with reparse-point-aware flags; do not rely only on a prior path check followed by a separate path-based open.
- Verify volume, final resolved path, file type, owner, and DACL from the opened handle.
- Create temporary files exclusively in the already-verified directory on the same volume.
- Flush file contents before replacement; use a handle-based atomic replacement operation; then reopen and verify the final file and its DACL.
- Reject hard-link surprises where the chosen API permits reliable detection; document any residual Windows filesystem limitation.
- Do not follow reparse points during traversal. A path check followed by a later open is vulnerable to TOCTOU and is not acceptable as the final control.
- On any partial write, crash, replacement failure, or verification mismatch, retain the previous known-good blob and fail closed.

## Rotation and revocation

- Rotation is owner-authorized and creates a new key ID and identity epoch.
- The new protected blob must be verified before it becomes active.
- Revoke the old key ID and invalidate all pending challenges/sessions before accepting the new epoch.
- Never silently regenerate a missing, corrupt, or inaccessible key. Require explicit owner re-pairing.
- Secure deletion is not guaranteed on SSDs, journals, snapshots, backups, or copy-on-write filesystems; revocation must rely on key invalidation, not claims of forensic erasure.

## Mandatory Windows CI and runtime tests

| Test | Acceptance condition |
|---|---|
| Fresh directory | Exact owner-scoped DACL is applied and read back |
| Existing permissive directory | Rejected; never silently repaired while secrets may exist |
| Inherited broad ACE | Rejected |
| Wrong owner SID | Rejected |
| Null/unreadable DACL | Rejected |
| File with broader rights than parent policy | Rejected |
| Reparse-point directory/file | Rejected using handle-based checks |
| Parent path substitution race | No write outside the verified directory |
| Atomic replace interruption | Previous valid blob remains usable; partial blob never active |
| ACL tampering after initialization | Detected before key use |
| Rotation | New epoch active only after verification; old epoch rejected |
| Revocation | Old key ID and outstanding challenges rejected |
| Cross-user DPAPI | Unprotect fails; no fallback |
| Non-Windows host | Storage provider fails closed |

The tests must run on a Windows runner. At least one release-candidate test must also run under a non-administrator standard Windows account. CI tests prove the tested runner behavior only; they do not prove the user's machine configuration.

## Release gates

The Gateway must remain `UNPAIRED` / unavailable until all storage tests pass. No named-pipe listener, EA telemetry trust, or account binding may be enabled before ACL and handle-based path controls are implemented and reviewed.

This storage contract is strictly read-only infrastructure. It must not add an order message type, alter execution locks, or change `execution_allowed=false`.

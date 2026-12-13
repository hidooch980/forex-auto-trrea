# MGX — Offline Prop-Firm Source Evidence Archive

## Purpose

This module archives a manually supplied official-rule document under a local evidence root, computes SHA-256 from the actual bytes, and later verifies those bytes. The original source document is not committed to this repository. No URL is fetched and no network, MT5, broker, account-data, activation, or order path is added.

## Commands

Archive a manually obtained document:

```bash
python -m mgx.prop_firm_source_evidence archive --source ./imports/official-rules.pdf --evidence-root ./local-evidence
```

The command returns a local relative `source_document_ref` (for example `archive/<sha256>_official-rules.pdf`). Put that exact reference and returned SHA-256 into the manually prepared rule snapshot. Ledger append now requires the evidence root and verifies that the referenced file's actual bytes match `content_sha256`; a missing file, unsafe path, or mismatch prevents the event from being appended.

Append to the local audit ledger only after the archive step:

```bash
python -m mgx.prop_firm_rule_ledger append --identity ./mt5-identity.json --candidate ./candidate-rules.json --ledger ./local-evidence/prop-rules.jsonl --evidence-root ./local-evidence
```

Verify the ledger chain and every referenced source document:

```bash
python -m mgx.prop_firm_rule_ledger verify --ledger ./local-evidence/prop-rules.jsonl --evidence-root ./local-evidence
```

Verify one archived document independently:

```bash
python -m mgx.prop_firm_source_evidence verify --source-ref "archive/<sha256>_official-rules.pdf" --evidence-root ./local-evidence --sha256 <64-hex-sha256>
```

## Safety and integrity

- Source files must be regular files outside the evidence root; symlink sources and symlink path components are rejected.
- Archive paths are generated internally from the SHA-256 and a sanitized basename. Existing destinations and pre-existing manifests are never overwritten or removed.
- The archive copy is re-hashed after writing and flushed to disk. A per-file JSON manifest records only schema, relative path, hash, byte size, UTC import time and the disabled execution invariant.
- Verification rejects absolute paths, traversal, missing files, symlink escapes, non-regular files and hash mismatches.
- A missing or changed document fails closed. Re-importing identical bytes is rejected as a duplicate rather than overwriting evidence.
- Manifest integrity is not cryptographically authenticated. The manifest is descriptive metadata; verification independently hashes the document bytes.
- SHA-256 proves byte integrity relative to the recorded import hash only. It does not prove publisher identity, official status, legal validity, retrieval time, or that the source URL actually served those bytes.
- Keep source documents and manifests in a user-controlled local folder with separate backups. Do not upload sensitive documents or account information to GitHub. This feature does not implement restore or remote backup.

## Non-authorization invariant

This archive is evidence storage only. It cannot approve or activate a rule snapshot and always reports `execution_allowed=false`.

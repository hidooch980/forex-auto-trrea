# MGX — Independent Offline Owner-Review Package Audit

## Purpose and boundary

This second-stage checker validates the structure, deterministic package checksum, decision/status consistency, evidence summary flags and unconditional non-authorization fields in a previously generated owner-review JSON file.

It does **not** independently re-open source documents or the ledger, authenticate the actor, prove publisher identity, validate the legal meaning of prop-firm rules, or provide a trusted timestamp. Those claims remain bounded by the original package generator and the local evidence workflow. A PASS is not a legal, financial, source-authenticity or execution approval.

## Command

```bash
python -m mgx.prop_firm_owner_review_audit --package ./local-evidence/owner-review-package.json
```

Exit code 0 means the package passed these structural checks. Exit code 1 means one or more checks failed. The JSON report always sets `execution_allowed=false`.

## Checks

- Exact package schema and allowed field sets; unexpected top-level or nested fields fail.
- Recomputed SHA-256 over canonical package content excluding `package_sha256`.
- Exact mapping between owner decision, package status and decision meaning.
- Owner actor/timestamp requirements; explicit UTC offset required for non-pending decisions.
- Source evidence and ledger summary must be marked valid, hashes must be well-formed and internally consistent.
- Every authorization, activation, account-data and network-use flag must remain false.
- The owner decision must never claim authentication.

## Limitations

The package checksum detects accidental or unsophisticated modification only; an editor can change the package and recompute the hash. There is no digital signature, trusted timestamp, independent witness, immutable storage or remote anchor. A maliciously regenerated internally consistent package can pass. Keep original source files, manifests, ledger and package in a protected local backup. Test fixtures are synthetic and do not establish facts about any real firm.

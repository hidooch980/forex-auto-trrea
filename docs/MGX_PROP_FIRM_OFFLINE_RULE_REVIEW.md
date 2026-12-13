# MGX — Offline Prop-Firm Rule Snapshot Review

## Purpose

This tool compares two rule-document snapshots that an operator has already imported. It does not discover firms online, fetch documents, monitor websites, connect to MT5, or activate a changed rule set.

## Required identity evidence

The MT5 metadata envelope uses schema `mgx.mt5-broker-metadata.v1` and contains the terminal's `company`, `server`, and UTC observation time plus the owner-reviewed alias registry. A broker company/server string is not independent proof of a prop-firm brand. Only exact reviewed aliases can resolve identity; ambiguity and unknown identities block rule review.

## Rule snapshot envelope

Each current/candidate document is supplied as a JSON object with schema `mgx.prop-rule-document.v1` and these required fields:

- `firm_id`, `product_id`, `phase` (`challenge`, `verification`, or `funded`)
- `version`, `official_source_url`
- `retrieved_at_utc`, `effective_from_utc`
- `content_sha256` (64 hexadecimal characters)
- `source_document_ref` (operator's local evidence reference)
- `imported_by`

The source URL must use HTTPS and a domain already present in the owner-reviewed alias record. The tool validates metadata and provenance references; it does not fetch the URL or independently verify the PDF/document bytes. The operator must calculate SHA-256 from the exact imported document and retain the source file.

## Comparison outcomes

- `CURRENT`: same version and content hash for the exact firm/product/phase scope.
- `UPDATE_DETECTED`: initial snapshot or version/hash change; candidate remains pending owner review.
- `RULE_UNVERIFIED`: unknown/ambiguous identity, malformed evidence, untrusted domain, or firm/product/phase mismatch.

Challenge, verification, and funded snapshots are separate scopes. A snapshot from one phase cannot be substituted for another.

## CLI

Identity-only assessment:

```bash
python -m mgx.prop_firm_offline_bridge --metadata mt5-metadata.json --aliases prop-aliases.json
```

Initial snapshot import (no current snapshot yet):

```bash
python -m mgx.prop_firm_offline_bridge --metadata mt5-metadata.json --aliases prop-aliases.json --candidate-rules candidate-rules.json
```

Compare a candidate against the currently retained snapshot:

```bash
python -m mgx.prop_firm_offline_bridge --metadata mt5-metadata.json --aliases prop-aliases.json --current-rules current-rules.json --candidate-rules candidate-rules.json
```

## Non-negotiable safety state

Every result sets `activate_candidate=false` and `execution_allowed=false`; owner review remains required. This module does not persist snapshots or maintain an append-only history ledger yet. Keep current and candidate source documents and their hashes under operator-controlled local versioning. A later history-store implementation must be separately reviewed and must preserve the same fail-closed behavior.

No live orders, demo orders, broker adapter, web polling, external API, credential handling, or account-data export is introduced.

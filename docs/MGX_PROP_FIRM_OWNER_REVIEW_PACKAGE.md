# MGX — Offline Prop-Firm Owner Review Package

## Purpose

Build a local JSON dossier that joins an exact owner-reviewed firm identity assessment, one product/phase-scoped imported rule snapshot, verified archived source bytes, and a valid hash-chained local ledger event. It is a review packet, not an authorization token.

## Prerequisites

1. Manually export MT5 broker metadata and maintain the exact alias registry reviewed by the owner.
2. Manually import the rule document and archive it with `mgx.prop_firm_source_evidence`.
3. Append the snapshot to the local ledger with `mgx.prop_firm_rule_ledger`, which requires the evidence root.
4. Build the owner-review package only after the snapshot is present in the verified ledger.

## Command

```bash
python -m mgx.prop_firm_owner_review \
  --identity ./mt5-identity.json \
  --candidate ./candidate-rules.json \
  --ledger ./local-evidence/prop-rules.jsonl \
  --evidence-root ./local-evidence \
  --decision PENDING \
  --output ./local-evidence/owner-review-package.json
```

To record a local operator disposition (not authenticated proof):

```bash
python -m mgx.prop_firm_owner_review \
  --identity ./mt5-identity.json \
  --candidate ./candidate-rules.json \
  --ledger ./local-evidence/prop-rules.jsonl \
  --evidence-root ./local-evidence \
  --decision ACCEPT_FOR_REVIEW \
  --owner-actor "local-owner-label" \
  --decision-at-utc "2026-12-09T11:00:00Z" \
  --output ./local-evidence/owner-review-package.json
```

The output is created with exclusive-create semantics and is never overwritten. Choose a new output path for a new review packet.

## Fail-closed checks

- Identity must resolve through an exact owner-reviewed alias; no fuzzy matching.
- Firm, product and phase scope must validate; Challenge, Verification and Funded remain distinct.
- The referenced source document must exist under the local evidence root and its actual bytes must match the snapshot SHA-256.
- The complete ledger hash chain and all linked source files must verify.
- The exact candidate snapshot must appear exactly once in the verified ledger.
- Missing/changed source, corrupt ledger, identity mismatch, scope mismatch or absent ledger event rejects package creation.

## Owner decision semantics

- `PENDING`: no actor or timestamp is claimed.
- `ACCEPT_FOR_REVIEW`: records a local label and UTC timestamp meaning accepted for a later review step only; package status becomes `ACCEPTED_FOR_LATER_REVIEW`.
- `REJECT`: records a local label and UTC timestamp meaning rejected by the recorded operator; package status becomes `REJECTED_BY_RECORDED_OPERATOR`.
- `PENDING` packages use `READY_FOR_OWNER_REVIEW`. Non-pending decision timestamps must explicitly resolve to UTC.
- The actor label is self-asserted, not authenticated. The timestamp is caller-supplied, not trusted or independently timestamped.
- The package SHA-256 detects changes relative to the generated package bytes; it is not a digital signature.

## Non-authorization invariants

Every package contains `activate_candidate=false`, `rules_activated=false`, `execution_allowed=false`, and `account_data_included=false`. Accepting a package does not activate rules, unlock any account profile, enable an EA, connect a broker, or authorize an order. No URL fetch, polling, network service, MT5 connection, or external data transfer is performed.

Source documents, manifests, ledger and generated package remain in the user's local evidence folder. Do not commit real prop-firm documents or account metadata to GitHub. Test fixtures are synthetic and do not verify any real firm's rules.

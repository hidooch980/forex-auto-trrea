# MGX — Offline Prop-Rule Change Review Dossier

## Purpose

This module joins an independently structurally audited owner-review package
with a comparison report produced by `mgx.prop_firm_rule_fact_diff`. It creates
one read-only dossier containing the exact scope, previous/candidate comparison,
hash references, and a human-review checklist. It does not modify the owner
package, rule ledger, or multi-stage review journal.

## Inputs and checks

- The owner-review package must pass `audit_owner_review_package`.
- The diff report must have the expected schema, all five categories, internally
  consistent changed-category flags, and false execution/activation flags.
- Firm, product, and phase must exactly match between the owner package and diff.
- Candidate version and document SHA-256 must match the owner package snapshot.
- The dossier stores SHA-256 references to both inputs and its own canonical
  content. These hashes detect accidental mismatch/tampering only when the
  expected hash is independently retained; they are not digital signatures.

## Human review checklist

For each changed category, reviewers are prompted to reopen both archived
documents, verify cited locations and transcription, check units/calculation
basis/time zones, and record unresolved ambiguity. If a document changed but
mapped categories did not capture a difference, a separate full-document review
checklist is still required.

A report marked `NO_CHANGE_DETECTED` creates a context dossier with no change
checklist. This means no difference was detected in the five manually mapped
categories and metadata; it is not proof that the full documents are identical
or that no other policy changed.

## Command

```bash
python -m mgx.prop_firm_rule_change_dossier \
  --owner-package ./local-evidence/owner-review-package.json \
  --diff-report ./local-evidence/rule-diff-report.json \
  --output ./local-evidence/rule-change-review-dossier.json
```

Output is created exclusively; an existing output file is not overwritten.
The command is local and read-only with respect to its inputs.

## Limitations and safety

- The diff report is structurally validated, not cryptographically signed or
  independently recomputed by this dossier builder.
- Manual extraction accuracy, completeness, publisher identity, source
  currentness, and legal meaning remain unverified.
- Actor labels are not authenticated reviewer identities.
- Dossier creation is not a review decision, rule acceptance, rule activation,
  or trading authorization.
- No network, crawling, MT5/broker access, account data, or external service is
  used. `rules_activated=false` and `execution_allowed=false` are mandatory.
- Tests use synthetic fixtures only; no real prop firm or source document has
  been reviewed.

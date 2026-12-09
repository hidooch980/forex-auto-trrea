# MGX Offline Multi-Stage Prop-Rule Review Workflow

## Purpose and boundary

This module adds a local-only, ordered review journal for an already-built and
structurally audited owner-review package. It does not import rules, retrieve
web pages, contact a broker, inspect live accounts, activate rules, or authorize
trading. Every safety flag remains false.

## Required order

1. **Identity review** — confirm the exact firm identity evidence and alias match.
2. **Product/phase review** — separately review the exact product and phase scope.
3. **Rule-change review** — review the imported rule snapshot and its documented
   differences. This stage records a reviewer disposition; it does not interpret
   legal meaning automatically.
4. **Owner decision** — record ACCEPT or REJECT after the prior reviews.

Each stage requires a non-empty actor label different from labels used at earlier
stages. Labels are unverified operator-entered text, not authenticated identities.
Timestamps must be ISO-8601 UTC. ACCEPT advances to the next stage; REJECT ends
the workflow. The final ACCEPT state is **ACCEPTED_FOR_LATER_REVIEW**, not rule
approval, activation, or execution permission.

## Local API

```python
from mgx.prop_firm_review_workflow import append_review_step, verify_review_workflow

append_review_step(
    "./local-evidence/review.jsonl",
    package,
    stage="IDENTITY_REVIEW",
    decision="ACCEPT",
    actor_label="reviewer-label",
    recorded_at_utc="2026-12-09T10:00:00Z",
)
report = verify_review_workflow("./local-evidence/review.jsonl", package)
```

The package must first pass `audit_owner_review_package`. Every journal event is
bound to that package's SHA-256. Verification checks exact schema, sequence,
stage order, distinct reviewer labels, UTC timestamps, previous-event hash,
event hash, and fail-closed flags.

## Operational limitations

- The journal is local JSONL and intended for one writer at a time; it has no
  cross-process locking or concurrent-writer safety.
- Hash chaining is tamper-evident, not immutable. A person able to rewrite the
  whole file can rebuild the chain. Keep a separate protected backup.
- No digital signatures, trusted timestamp, authenticated reviewer identity,
  independent witness, publisher authenticity, or legal interpretation is
  provided.
- A PASS verifies structure and internal consistency only. It does not establish
  that the source is official or that any prop-firm rule is current.
- Synthetic unit tests do not represent a real firm, real source document, or
  completed human review.
- This workflow is separate from the MT5 EA and cannot alter execution gates.

## Verification

Run the repository's Python test workflow. A local journal can be checked with:

```bash
python -m mgx.prop_firm_review_workflow --package ./local-evidence/owner-review-package.json --journal ./local-evidence/review.jsonl
```

The command is read-only. Appending a review event requires an explicit local
caller of `append_review_step`.

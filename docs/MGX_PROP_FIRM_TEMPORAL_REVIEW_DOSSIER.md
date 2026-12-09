# MGX Temporal Rule Review Dossier

This module binds the existing owner-reviewed change dossier to the offline temporal assessment and pairwise conflict scan.

## Behavior
- Requires exact firm/product/phase scope and candidate version/hash binding.
- Requires temporal and conflict reports to carry the expected schema and fail-closed authorization flags.
- A detected same-version/same-effective-date conflict, retroactive effective date, same-date conflict, or impossible future retrieval blocks progression with `BLOCKED_PENDING_SOURCE_REVIEW`.
- Non-blocked outcomes remain human-review-only; this is not rule activation or a legal applicability decision.
- Expiry is not inferred because the current source snapshot schema has no expiry field.

## CLI
```bash
python -m mgx.prop_firm_temporal_review_dossier \
  --owner-package ./local-evidence/owner-review-package.json \
  --diff-report ./local-evidence/rule-diff.json \
  --temporal-assessment ./local-evidence/temporal-assessment.json \
  --conflict-scan ./local-evidence/conflict-scan.json \
  --output ./local-evidence/temporal-review-dossier.json
```

All inputs are local JSON. No website polling, external API, broker/MT5 access, account data, rule activation, or trade execution is performed. Actor labels are not authenticated; report hashes do not prove source publisher identity or legal meaning.

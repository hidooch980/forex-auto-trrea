# MGX Offline Prop-Firm Rule Temporal Audit

The temporal audit reviews a manually supplied list of archived rule snapshots for one exact firm/product/phase scope. It verifies each source document against the local evidence archive and checks UTC retrieval/effective timestamps.

## Statuses

- `TEMPORALLY_CONSISTENT_CANDIDATES`: no temporal conflict found among the supplied effective snapshots.
- `STALE_CANDIDATE_PRESENT`: at least one supplied snapshot predates a later-effective snapshot in the same scope.
- `SCHEDULED_ONLY`: no supplied snapshot is effective at the requested as-of time.
- `CONFLICTED`: the same version or effective timestamp is associated with different document hashes.
- `UNVERIFIED`: chronology cannot be trusted.

A scheduled future-effective document is not automatically an error. All timestamps must include UTC (`Z` or `+00:00`). Mixed firm/product/phase inputs are rejected rather than compared.

## CLI

```bash
python -m mgx.prop_firm_rule_temporal_audit \
  --identity ./local-evidence/mt5-identity.json \
  --snapshots ./local-evidence/rule-snapshots.json \
  --evidence-root ./local-evidence \
  --as-of-utc 2026-12-09T12:00:00Z
```

The snapshots input is a JSON array of existing snapshot envelopes. The module performs no website fetch, polling, broker/MT5 access, account-data export, rule activation, or trade execution.

## Important limits

This is a temporal consistency screen, not a legal determination of which policy governs an account. It cannot prove the publisher's identity, completeness of the supplied snapshot list, or that a later document supersedes an earlier one. A detected stale candidate or conflict requires full source-document review by a qualified human. Hash verification establishes byte consistency with the local archive only.

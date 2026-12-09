# MT5 export review status report

`mgx.mt5_review_status_report` builds a read-only report from one hash-validated review dossier and its decision JSONL ledger.

- Each dossier item is reported as PENDING_REVIEW or DECISION_RECORDED.
- The report carries forward the source-diff hash, exact account/server/currency/period/timezone scope, and both raw/normalized evidence manifests.
- The summary counts decisions and outstanding items and includes the verified ledger event count and terminal hash.
- The ledger is read once; the same in-memory event snapshot is both verified and rendered, avoiding a verify-then-reread time-of-check/time-of-use gap.
- A fully decided dossier is not proof of authentic source exports, complete broker history, or a correct explanation of differences.
- Tampered or out-of-scope decision ledgers are rejected before report generation.
- No financial ledger mutation, rule activation, network access or order execution is performed.


## Reviewer assertions and evidence references

- Every recorded decision is explicitly marked as a reviewer assertion, not an independently established fact. Reviewer identity remains unauthenticated.
- Evidence references are operator-supplied labels only. The decision ledger does not open, hash, authenticate, or verify the referenced files or their contents; reports therefore set `evidence_refs_verified=false`.
- Each event is review-only and carries `decision_effect=REVIEW_ONLY_NO_FINANCIAL_MUTATION`. These decisions cannot modify financial history, activate rules, or authorize execution.
- The verifier rejects events that claim verified evidence references or omit/change these fixed authority-boundary fields, even if an event hash is recomputed.

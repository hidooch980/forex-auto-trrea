# MT5 export review status report

`mgx.mt5_review_status_report` builds a read-only report from one hash-validated review dossier and its decision JSONL ledger.

- Each dossier item is reported as PENDING_REVIEW or DECISION_RECORDED.
- The report carries forward the source-diff hash, exact account/server/currency/period/timezone scope, and both raw/normalized evidence manifests.\n- The summary counts decisions and outstanding items and includes the verified ledger event count and terminal hash.\n- The ledger is read once; the same in-memory event snapshot is both verified and rendered, avoiding a verify-then-reread time-of-check/time-of-use gap.
- A fully decided dossier is not proof of authentic source exports, complete broker history, or a correct explanation of differences.
- Tampered or out-of-scope decision ledgers are rejected before report generation.
- No financial ledger mutation, rule activation, network access or order execution is performed.

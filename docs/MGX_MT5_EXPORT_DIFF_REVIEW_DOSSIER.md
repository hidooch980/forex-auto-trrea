# MT5 independent export difference review dossier

mgx/mt5_export_diff_review_dossier.py builds a local, offline, read-only human-review package from an mgx.mt5-independent-export-diff.v1 report.

- Every added, removed, or changed deal is a separate PENDING review item.
- The dossier binds the canonical comparison hash, exact account/server/currency/period scope, both raw and normalized SHA-256 values, manifest references and mapping versions.
- It does not authenticate the reviewer, persist reviewer decisions, infer the cause of a difference, or mutate the financial ledger.
- An identical comparison still requires a scope acknowledgement; it is not proof of export completeness.
- execution_allowed, financial_ledger_mutation_allowed, and rules_activated remain false.

Synthetic tests only. No broker connection, account upload, real export, MetaEditor compile, Strategy Tester or terminal validation.

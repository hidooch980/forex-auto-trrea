# MT5 export review decision ledger

The offline module mgx/mt5_review_decision_ledger.py appends one decision per review item to a local JSONL hash chain.

- Each event binds the exact dossier SHA-256 and item ID, decision, reviewer label, UTC timestamp, rationale and evidence references.
- Supported decisions: CONFIRMED_SOURCE_DIFFERENCE, NORMALIZATION_ISSUE, NO_ACTION_REQUIRED, REQUIRES_MORE_EVIDENCE and UNABLE_TO_DETERMINE.
- Duplicate decisions for the same item are rejected; verify detects sequence, scope, timestamp and hash-chain tampering.
- Reviewer labels are self-asserted. Identity is not authenticated; the hash chain is tamper-evident, not immutable.
- No decision mutates financial history, activates rules or authorizes execution. Single local writer only; synthetic tests only.

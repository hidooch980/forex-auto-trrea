# MGX Decision & Evidence Registry — Phase 1

## Purpose
Provide one typed interface for evidence registration, decision capture, independent review and append-only history. Every record is written as an event of type `decision` in the existing SHA-256 chained intelligence ledger, with a record_kind discriminator. The registry rebuilds its indexes from ledger events using each event's unique event ID (never the subject/instrument ID). Multiple evidence records for one instrument therefore remain distinct, and review state is reconstructed from appended review events.

## Evidence contract
Each evidence record includes evidence ID, subject/instrument, kind, title, source IDs, dataset ID, capture and record timestamps, content hash, quality status and limitations. Missing source lineage, duplicate IDs, invalid timestamps and invalid quality labels are rejected. Evidence with FAIL quality cannot support a decision. REVIEW quality forces NEEDS_MORE_EVIDENCE.

A content hash binds a reference to bytes only if the application computes it from the exact retained bytes. The current module does not fetch, retain or authenticate external source documents.

## Decision contract
Each decision records subject, title, proposal, owner identity label, supporting evidence, contradicting evidence, assumptions, alternatives and invalidation conditions. It cannot be recorded without supporting evidence; evidence must match the subject and must not have FAIL quality.

## Review and approval
- Reviewer identity must differ from the decision owner.
- Only OWNER_FINAL_REVIEW may record APPROVED in the registry contract.
- Review outcomes and rationale append new events; existing records are not overwritten.
- Terminal APPROVED/REJECTED/SUPERSEDED decisions cannot be edited in place; create a new decision linked by application-level supersession in a future extension.
- An APPROVED state is an audit record only. It is not authenticated proof of a human action, a policy approval token, or permission to publish, connect accounts, spend money or execute trades.

## Integrity and limitations
The registry reuses the existing hash-chained ledger and does not create a competing store. Replay checks decision subject consistency and rejects review events that refer to decisions not yet present in the event stream. Hash chaining is tamper-evident only when the trusted head is independently anchored. The in-memory ledger and local JSONL export are not production-grade immutable storage. No database, signature verification, role directory, UI, external source connector, broker or order path is connected.

## Test
`python -m unittest mgx.tests.test_decision_registry -v`

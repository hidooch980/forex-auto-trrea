# MGX — Local Prop-Firm Rule Audit Ledger

## Purpose and scope

`mgx.prop_firm_rule_ledger` adds a local JSONL append-only event file for manually imported rule snapshots. Each accepted event records the rule snapshot, assessment status/reason, sequence number, UTC record time, prior event hash, and its own SHA-256 event hash.

The ledger is offline. It does not fetch official documents, poll domains, connect to MT5 or a broker, transmit account data, activate rules, or place orders.

## Commands

Verify an existing ledger:

```bash
python -m mgx.prop_firm_rule_ledger verify --ledger ./local-evidence/prop-rules.jsonl
```

Append an initial snapshot after manually importing the official document and calculating its SHA-256:

```bash
python -m mgx.prop_firm_rule_ledger append --identity mt5-identity.json --candidate candidate-rules.json --ledger ./local-evidence/prop-rules.jsonl
```

Append a candidate compared with the current snapshot:

```bash
python -m mgx.prop_firm_rule_ledger append --identity mt5-identity.json --current current-rules.json --candidate candidate-rules.json --ledger ./local-evidence/prop-rules.jsonl
```

A duplicate snapshot import is idempotent and does not create another event. Invalid identity, source, schema, product, or phase is rejected before append. A changed candidate is recorded as pending review, never activated.

## Integrity model and limitations

- Each event hash covers its canonical JSON representation excluding the `event_hash` field itself.
- Each event references the preceding event hash; sequence numbers must be continuous.
- Verification detects altered content, broken links, duplicate IDs, malformed events, and sequence gaps.
- The ledger is tamper-evident, not immutable. A person with write access can delete or replace the entire file or rewrite the full chain.
- No digital signatures, trusted timestamp, remote anchoring, or independent storage are implemented.
- Use one writer at a time. Concurrent appenders are not supported.
- Back up the ledger and source documents independently. A later protected-store/anchor design requires separate review.

## Safety invariants

Every append result and verification report keeps `execution_allowed=false`; rule imports never set `activate_candidate=true`. The ledger is evidence history only, not the active rules database or an authorization source.

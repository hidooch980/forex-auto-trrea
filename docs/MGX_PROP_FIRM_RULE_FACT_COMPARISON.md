# MGX — Offline Prop-Firm Rule Fact Comparison

## Purpose and strict boundary

This module compares two operator-prepared, manually extracted rule-fact sets.
It is an offline comparison aid, not a document parser, legal interpreter,
official-source verifier, or trading signal. It never fetches a URL, polls a
firm, contacts MT5/brokers, activates a candidate rule, or enables execution.

## Required input

Each side needs:
1. A valid `mgx.prop-rule-document.v1` snapshot with exact firm/product/phase,
   version, effective date, HTTPS source URL, document SHA-256, and local
   `source_document_ref`.
2. A `mgx.prop-rule-facts.v1` JSON file manually prepared by the operator.
3. Both original documents already archived under the same local evidence root.

The source-evidence verifier hashes the archived document bytes and checks that
the facts envelope is bound to the exact snapshot hash and source reference.
This establishes byte consistency, not publisher identity or correctness of
the manual extraction.

## Mandatory categories

All five categories must be explicitly present on both sides:

- `daily_loss_limit`
- `max_total_drawdown`
- `news_trading`
- `weekend_holding`
- `position_size_leverage`

Each category has `status` equal to `STATED` or `NOT_STATED`, and an
`items` array. `NOT_STATED` must have an empty array; `STATED` must have at
least one item. Every item has a stable `rule_id`, verbatim/manual `value`,
`unit`, and a page/section `source_locator`. Use `NOT_STATED` only when the
reviewer has checked the document and found no statement in that category; do
not use it to mean “not yet reviewed”.

Example shape (illustrative values only, not firm rules):

```json
{
  "schema_version": "mgx.prop-rule-facts.v1",
  "firm_id": "reviewed-firm",
  "product_id": "evaluation-two-step",
  "phase": "challenge",
  "version": "operator-entered-version",
  "source_document_ref": "archive/<document-hash>_rules.pdf",
  "document_sha256": "<64-hex-sha256>",
  "extraction_method": "MANUAL",
  "categories": {
    "daily_loss_limit": {
      "status": "STATED",
      "items": [
        {
          "rule_id": "daily-loss",
          "value": "operator-transcribed value",
          "unit": "operator-transcribed unit",
          "source_locator": "PDF page 4 / Daily Loss"
        }
      ]
    },
    "max_total_drawdown": {"status": "NOT_STATED", "items": []},
    "news_trading": {"status": "NOT_STATED", "items": []},
    "weekend_holding": {"status": "NOT_STATED", "items": []},
    "position_size_leverage": {"status": "NOT_STATED", "items": []}
  }
}
```

Replace every illustrative field with values from the actual manually imported
document. Never use this example as a real prop firm's rule.

## Comparison outcomes

- `RULE_FACTS_CHANGED`: one or more category facts, values, units, source
  locators, or stated/not-stated statuses differ.
- `UNMAPPED_DOCUMENT_CHANGE`: the document version/hash changed but the five
  mapped categories did not capture a difference. Full document review remains
  mandatory; the engine does not infer that the change is harmless.
- `SNAPSHOT_METADATA_CHANGED`: the document version/hash and mapped facts match, but the recorded official source URL or effective date changed.
- `NO_CHANGE_DETECTED`: both document version/hash, relevant snapshot metadata, and mapped facts match.
  This is not a guarantee that the document contains no other changes.

For changed rules, the report shows old and candidate transcribed values and
source locators. It deliberately does not label a change as safer, riskier,
more permissive, or more restrictive. A numeric-looking value is treated as
text: percentages, currencies, balance/equity bases, time zones, event windows,
and calculation methods require human interpretation.

## Command

```bash
python -m mgx.prop_firm_rule_fact_diff \
  --identity ./local-evidence/mt5-identity.json \
  --current ./local-evidence/current-rules.json \
  --candidate ./local-evidence/candidate-rules.json \
  --current-facts ./local-evidence/current-facts.json \
  --candidate-facts ./local-evidence/candidate-facts.json \
  --evidence-root ./local-evidence
```

The command is read-only. It does not append to the ledger or alter the
multi-stage review package. Feed its report into human review only after
checking every source page and the full documents.

## Limitations and safety

- Extraction is manual; omissions, transcription errors, translation errors,
  and incorrect source locators remain possible.
- A SHA-256 match proves archived-byte integrity relative to the supplied
  snapshot, not official publisher identity, authenticity, legal validity, or
  currentness.
- Exact firm/product/phase matching is required. Challenge, verification, and
  funded phases cannot be compared across scopes.
- The report is a review aid, not legal, financial, or compliance advice.
- All outputs keep `rules_activated=false` and `execution_allowed=false`.
- Tests use synthetic documents and do not validate any actual firm or rules.

# ASI MGX XAUUSD adverse-feed drill and decision trace

This standalone offline lab does not feed any deployed agent, EA, order or
model promotion. It records the evaluation clock, latest closed M5 bar,
a digest of the evidence snapshot, gate state, reason codes, and any
research-only pattern IDs. Raw quotes or account details are not journaled.
The fixture is synthetic.

    python mt5/gold_adverse_lab.py demo > gold-adverse-demo.json

The synthetic scenarios cover disconnect, reconnect with an old candle,
missing bars, a spike in assumed round-trip costs, unknown news, and a
duplicate recovery candle. Cold start and recovery require two consecutive
new healthy M5 closes. Duplicate bars never advance that requirement. Age
is evaluated against the external evaluator clock instead of accepting the
feed's as-of timestamp. The last synthetic pattern is research only.

## Detection of a removed tail

A hash chain alone cannot detect deletion of its valid tail. Persist the
checkpoint candidate's run ID, record count and head digest in a custody domain
the journal writer cannot edit, and bind the verifier to the expected run ID.
Do not accept a replacement head from the journal, copy an alleged trusted
head from an unverified report, or treat a same-machine file as independent
custody. For a test only, the fixture's known-good head can be copied to a
separate test file, before fault injection.

    python mt5/gold_adverse_lab.py verify --report gold-adverse-demo.json --run-id synthetic-xauusd-adverse --trusted-head retained-head.json

Missing, truncated, extended, changed or reordered trace content causes
rejection against a trusted expected head. A self-supplied checkpoint is not
evidence of integrity. The app cannot authenticate filesystem custody. An
independent service, verified identity, protected retention, and agent/MT5
integration are intentionally not provided. This does not change the separate
native or Python order-lifecycle journal. The test trace is a finished
snapshot, not a production journal writer, crash-recovery mechanism or service.

# MGX MIEDS Opportunity Builder

## Role

`mgx.mieds_opportunity_builder` binds an analyst-authored MIEDS opportunity
hypothesis to GFIMAC records accepted by the point-in-time persisted evidence
intake. It does not derive prices, indicators, signals, risk approval or prop
compliance from missing information.

## Assembly contract

- The evidence snapshot must be `READY_FOR_ANALYST_ASSEMBLY`.
- Instrument and as-of cutoff must exactly match the persisted snapshot.
- The draft cannot contain caller-authored Evidence objects.
- Supporting and counter-evidence IDs must refer to records in the snapshot.
- Evidence objects are reconstructed from persisted record values, categories,
  source IDs, event timestamps, quality metadata and source versions.
- A record cannot be both supporting and counter-evidence.
- A nonempty explicit IANA session calendar is mandatory. Holiday dates must
  be supplied explicitly; this module does not claim to fetch official feeds.
- MIEDS scanner is called through the store-owned source-health wrapper.
- Existing trigger, age, risk, prop, session and score gates remain in force.

## Output semantics

A `CANDIDATE_FOR_HUMAN_REVIEW` is a research candidate only. It is not a
broker instruction, a promise of future price behavior, or permission to trade.
The result always carries `human_review_required=true` and
`execution_allowed=false`. The optional `persist_opportunity_assembly` helper
writes an idempotent initial `DISCOVERED` lifecycle event to the Phase 3 journal.
Its `actor_ref` is an attribution label only, not authenticated identity.

## Limitations

The analyst must supply the hypothesis, entry map, score components, risk and
prop gate states, trigger confirmation and applicable session definitions.
The baseline score contract is explicitly unvalidated until calibrated on
frozen historical and out-of-sample datasets. No live feed, account connection,
broker adapter, persistent scheduler, external identity, or MT5 terminal test
is created by this component.

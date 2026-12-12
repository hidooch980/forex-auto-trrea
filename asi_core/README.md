# ASI Core — Research Foundation

**Status:** research scaffold, not an Artificial General Intelligence or Artificial Superintelligence claim.

ASI Core is an isolated, testable orchestration foundation intended to host specialist systems such as MGX without giving the central coordinator authority to bypass their safety controls.

## Design principles

1. Evidence before claims: distinguish observed facts, assumptions, and unknowns.
2. Human authority: sensitive, external, irreversible, and financial actions require explicit human approval.
3. Deny by default: no execution adapter is included in this foundation.
4. Specialist isolation: specialists propose analyses; they do not inherit central authority.
5. Auditable memory: records are append-only in the application model and linked by hashes.
6. Reproducibility: deterministic core, standard-library runtime, automated tests.
7. No hidden services: this scaffold has no hosted runtime, database, external API, or background agent.

## Initial modules

- `constitution.md`: non-negotiable system rules.
- `architecture.md`: components and trust boundaries.
- `threat-model.md`: initial defensive threat model.
- `roadmap.md`: staged implementation and evidence gates.
- `src/asi_core`: minimal policy, orchestration, and evidence-ledger code.
- `tests`: deterministic unit tests.

## Run tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

## Current limitations

This is a source-level foundation only. It is not continuously running, self-learning, connected to live data, or validated as ASI. The ledger is an in-process data structure, not durable storage. No model weights, training pipeline, external tools, or execution connectors are included.

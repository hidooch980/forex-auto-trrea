# MGX Least-Privilege Authority Policy — Phase 1

## Capability model
Roles are deliberately narrow: RESEARCHER, COUNCIL_CHAIR, INDEPENDENT_REVIEWER, RISK_VETO_OFFICER, AUDITOR, OPERATOR and OWNER. The policy separates proposing, reviewing, vetoing, auditing and operating.

## Expanded research authority
- Researchers can read, submit evidence, propose decisions and request review.
- Council chairs can additionally suspend a council.
- Independent reviewers can record reviews but cannot propose the decision they review.
- Risk veto officers can veto research and suspend councils; they cannot change risk limits or grant execution permission.
- Auditors can export audit records and record review findings.
- Operators can submit evidence and request review, but cannot approve research or alter risk policy.

## Owner-gated actions
Broker account connection, risk-limit changes, paid services and public publishing require OWNER role plus explicit approval and a trusted approval verifier. A boolean supplied by an untrusted client is not sufficient proof; the verifier must be provided by a trusted application boundary.

## Hard system boundary
LIVE_ORDER is denied for every role, including OWNER, regardless of approval flags. This module does not implement account connection, spending, publishing, or trading. It does not authenticate identities; the application must map authenticated principals to roles and enforce this policy at every route, worker and UI boundary.

## Tests and limitations
Tests cover least privilege, role separation, owner-gated operations, and unconditional live-order denial. This module is a pure policy contract until integrated with authenticated identity and bypass-tested application boundaries.

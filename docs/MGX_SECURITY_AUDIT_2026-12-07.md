# MGX Security and Identity Audit — 2026-12-07

## Scope and evidence

This audit covers the repository-level Control Center authentication boundary and MGX durable-store initialization. It does not certify a deployed service or an external identity provider.

Verified code baseline: `fa3ed5047a329c6140db9de900ecda2939be8837`.

CI evidence on that exact baseline:
- Python checks: success.
- MGX Registry Tests: success.
- MGX Broker Intelligence Tests: success.
- The Python workflow includes the complete MGX suite (723 tests) and Control Center suite (69 tests), in addition to compilation and the other repository checks.

## Implemented controls

- Passwords are stored as salted scrypt hashes; unknown usernames trigger a dummy scrypt operation to reduce timing-based enumeration.
- Session tokens are random, stored as SHA-256 hashes, expire, and can be revoked.
- Session cookies default to HttpOnly, Secure and SameSite=Strict.
- Mutating authenticated routes require a CSRF token checked with constant-time comparison.
- Role checks are enforced at API handlers; an automated route audit requires every `/api/*` route to use `require_role` or `current_session`, except the deliberately public health and login routes.
- Login failures are throttled by source-IP and source-IP/account-pair buckets. IPv6 privacy addresses are grouped by `/64`; IPv4 remains exact-address keyed. Arbitrary forwarded-IP headers are not trusted. A global account-only lockout is deliberately avoided because it would allow targeted account denial of service.
- Missing or invalid authentication databases fail closed. Explicit bootstrap refuses to overwrite an existing file.
- MGX Phase 3 and source-health databases open in read/write-existing mode during normal operation. New-store creation uses exclusive file creation; normal constructors cannot request schema bootstrap.
- Phase 3 and source-health journals retain append-only triggers and hash-chain verification.

## Remaining security and operational blockers

1. **MFA / trusted IdP:** no independently trusted MFA or identity-provider integration is deployed. Local password authentication is not equivalent to enterprise identity assurance.
2. **Authenticated audit identity:** MGX `actor_ref` values remain attribution supplied by the application boundary; they are not cryptographic proof of the human principal. The pure MGX authority policy is not a substitute for an integrated identity provider and authorization gateway.
3. **Independent audit anchoring:** local SQLite hash chains can be replaced or rolled back by a privileged filesystem owner. External immutable storage and independently protected hash anchors are absent.
4. **Proxy-aware rate limiting:** the application uses the ASGI peer address and deliberately does not trust arbitrary forwarded-IP headers. A production reverse-proxy deployment needs an explicitly configured trusted-proxy boundary before per-client IP throttling can be relied on.
5. **Production deployment verification:** no deployed host, TLS termination, secret manager, external monitoring, penetration test, or incident-response drill is evidenced by repository CI.
6. **External providers and broker connectivity:** no live market-data provider or broker account adapter is connected; live execution remains disabled.

## Acceptance decision

Repository-level security controls are implemented and CI-verified for the stated code baseline. Production security is **not certified** until the external blockers above are independently evidenced. Passing CI does not authorize deployment, account connection, paid services, publication, or live trading.

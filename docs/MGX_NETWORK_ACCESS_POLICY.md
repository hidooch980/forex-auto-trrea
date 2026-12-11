# MGX Network Access Policy

## VPN-neutral application connectivity

MGX application connectivity is **VPN-neutral**. The application must not detect,
require, reject, enable, disable, or score a VPN. It must not block research,
dashboard access, public-source reads, or local analysis because of the apparent
public IP address, IP geolocation, ISP, network route, or a country inferred from
an IP address.

- No IP-geolocation or VPN-detection service is used as an application access gate.
- No country/region decision is derived from a public IP address.
- Network failures are reported as transport/provider failures (timeout, DNS,
  TLS, HTTP status, unavailable route, rate limit), not as proof of user location.
- Standard operating-system routing and proxy settings may be used by the network
  stack. MGX does not configure or force a VPN/proxy and does not promise that a
  provider is reachable through every network.
- If a provider is unreachable on a particular network, keep the source state
  unavailable/stale and allow other sources and offline workflows to continue.
  Never fabricate prices, news, quotes, broker status, or connectivity success.

## Separate legal and account-eligibility controls

This policy does **not** override a broker, prop firm, exchange, regulator, sanctions,
KYC, AML, residence, identity-document, or payment/withdrawal rule. MGX must not
recommend changing an IP address, using a VPN/proxy, misrepresenting residence,
or falsifying documents to evade such rules. Keep provider eligibility as a
separate, entity- and product-specific compliance decision based on truthful
residence and KYC information—not on IP geolocation.

A VPN connection is therefore neither proof of eligibility nor proof of
ineligibility. It is only a network transport choice.

## Execution and safety

Network reachability never grants trading permissions. All execution locks,
risk vetoes, human-approval requirements, and `execution_allowed=false`
defaults remain unchanged. Public-source probes are read-only and do not promote
a provider to `CONNECTED` or `TESTED` merely because an HTTP request succeeds.

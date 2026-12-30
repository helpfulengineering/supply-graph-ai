# Security Modes

OHM's **Security Mode** selects the deployment's identity, authorization, and trust
posture. It is a **distinct axis** from `SystemMode` (which governs matching/validation
rigor: `minimal` / `standard` / `strict`). The two are independent — any matching rigor
can combine with any security posture.

Configure it with a single environment variable:

```bash
OHM_SECURITY_MODE=peacetime   # or crisis | shielded
```

At runtime, code reads its posture from a `SecurityPolicy` rather than hard-coding
behavior:

```python
from src.config import get_security_policy

policy = get_security_policy()          # uses OHM_SECURITY_MODE
policy = get_security_policy("shielded")  # or an explicit mode
```

```bash
ohm identity security-policy
```

## Modes

| Mode | Optimizes for |
|------|---------------|
| `peacetime` | Convenience — normal, non-adversarial operation |
| `crisis` | Availability under degraded connectivity |
| `shielded` | Confidentiality / deniability under surveillance |

Security Mode is a **threat posture, not an urgency level**: a non-adversarial emergency
response runs `peacetime`. `crisis` and `shielded` address adversarial or surveilled
networks.

## Policy knobs by mode

| Knob | Peacetime | Crisis | Shielded |
|------|-----------|--------|----------|
| `require_auth_for_writes` | prod only | always | always |
| `custodial_keys_allowed` | yes | yes (batch onboard) | **no** |
| `grant_ttl_days` | 90 | 180 | 7 |
| `recovery` | `reissuance` | `reissuance` | `none` |
| `trust_bootstrap` | `tofu_registry` | `tofu_friendly` | `explicit_only` |
| `mdns_advertise` | on | on | **off** |
| `metadata_logging` | `full` | `full` | `minimal` |
| `registry_attestations` | `trust_on_follow` | `trust_on_follow` | `ca_pinned` |
| `anonymous_submission_allowed` | yes | yes | **no** (Slice M.2) |
| `open_registration` | yes | yes | **no** |
| `key_ttl_days` | 180 | 365 (offline grace) | 30 |
| `admin_break_glass` | **no** | yes (recorded) | **no** |

`open_registration` is the default when the operator has not stored a choice.
The stored choice — `open`, `invite`, or `closed` — overrides it. See
[What is wired today](#what-is-wired-today).

## Transport headers

**HSTS** is sent on secure origins only, `max-age=31536000; includeSubDomains`.
Not over plain HTTP, where browsers ignore it anyway and where sending it in
local development would pin `localhost` to https for a year on a developer's
own machine.

**Not preloaded.** Preload lists are effectively irreversible and removal takes
months, so submitting a domain is a decision its operator makes, not one a
framework makes for them. Add `preload` and submit the domain yourself if you
want it.

**CORS** allows any origin to read responses by default, set by
`OHM_CORS_ALLOW_ORIGIN`. That is right for a public catalogue: the anonymous
surface is open hardware published so anyone can build on it, and refusing a
browser the ability to read it would defeat the point. It is not a credential
leak — no `Access-Control-Allow-Credentials` is sent, so third-party script can
neither read a viewer's `sessionStorage` nor make a request carrying their
token. A node that is not a public catalogue sets the variable to its own
origin.

## Who may speak for the client

Everything keyed on a caller's address — the rate limiter, request logs, metrics
— is only as trustworthy as the set of proxies allowed to rewrite it.

Uvicorn's proxy-headers middleware replaces `request.client` with the address in
`X-Forwarded-For` **when the immediate peer is trusted**, and ignores the header
entirely when it is not. `FORWARDED_ALLOW_IPS` names those peers.

| Value | Effect |
|---|---|
| default (loopback + RFC1918 + `100.64.0.0/10`, where Azure Container Apps' ingress connects from) | Platform ingress is believed; a direct public caller's forwarded headers are ignored |
| `*` | **Every** peer is believed, and uvicorn then takes the *leftmost* `X-Forwarded-For` entry — the part the caller writes |

It was `*`. That is why the per-client rate limit could be evaded by sending a
different forwarded address on each request, and why one caller could exhaust
another's budget by naming them. The setting exists for a real reason —
`X-Forwarded-Proto` must be trusted or Starlette builds `http://` redirects
behind a TLS-terminating ingress — so the fix was to name the proxies, not to
stop trusting them. See `src/config/proxy_trust.py`.

**If your topology differs** — a reverse proxy on a public address, a service
mesh, an ingress outside those ranges — set `FORWARDED_ALLOW_IPS` to that
proxy's address or CIDR. The value replaces the default, so list every proxy.
The sign that it is needed: the log shows one `client_ip` for everybody. Widening it back to `*` is supported but means any peer
can claim to be any client.

**The website is a proxy that no address list can name.** On Azure Container Apps
its `/v1` proxy reaches the API from public addresses that change and that other
customers share. It proves itself with a secret instead: with `OHM_PROXY_SECRET`
set on both, the website sends the `X-Forwarded-For` it received as
`X-OHM-Forwarded-For`, next to `X-OHM-Proxy-Secret`. `WebsiteVisitorMiddleware`
believes the list only if the secret matches, then picks the visitor by the
`FORWARDED_ALLOW_IPS` rules above. It removes the secret from the request before
anything can log it.

- With no secret, or the wrong one, the caller keeps the address it connected from.
- The website drops a visitor's own copies of both headers. It cannot tell a forged
  `X-Forwarded-For` from a real one, so its ingress must append to that header.
- Calling the API by its internal app name was ruled out: Azure would report that
  hop as plain HTTP, and session cookies would lose `Secure`.

**The limiter counts per process.** With N workers the effective budget is
N x the configured rate: loose but bounded, and adequate for a coarse abuse
brake. It is not adequate for anything that must count exactly — an attempt
limit on a guessable secret needs shared state, because N chances per window
instead of one is the difference between a limit and a suggestion.

## What is wired today

- **Grant TTL** — `issue_grant` defaults to `grant_ttl_days`.
- **Write auth** — `require_write` / `require_admin` honor `require_auth_for_writes`.
- **Custodial mint** — `create_identity` is refused when `custodial_keys_allowed` is false.
- **Self-service registration** — an operator stores `open`, `invite`, or
  `closed` (`PUT /api/identity/registration`, or `ohm identity registration
  --set`). Unset, peacetime and crisis are open and shielded is closed, which
  is what `open_registration` still reports. A stored value overrides the mode,
  including opening registration on a shielded node. `closed` and `invite`
  refuse a signup that carries no invite. An admin mints a multi-use link
  (`ohm identity invite mint`, People → Invites) with an expiry and an
  optional use limit, and can revoke it. The link registers someone only while
  the setting is invite. A coordinator holds a node-scoped `coordinate` grant,
  issued by an admin (`ohm identity coordinate`, Settings → Grants) and shown
  with its expiry. It lasts 180 days in every mode. A coordinator mints and
  revokes invites and sees the member inventory — account names and each
  member's facilities — and cannot change storage, language-model credentials,
  or who may register, or read a private record. `members` visibility is only as
  private as that choice: on an open node it means anyone who signs up
  ([members visibility](members-visibility-adr.md)).
- **mDNS** — advertise and browse require env flag **and** role capability **and**
  `mdns_advertise` (so shielded never LAN-announces).
- **Directory** — under `ca_pinned`, `list_directory` only returns entries with a verified
  domain binding.
- **Metadata logging** — under `minimal`, identity-mint info logs drop DID/account detail,
  and the API's request and access lines drop the client address. A proxy in front of the
  node keeps its own log.
- **`anonymous_submission_allowed`** — reserved for moderated upstream push (Slice M.2).

See `notes/federated-identity-adr.md` for the design rationale.

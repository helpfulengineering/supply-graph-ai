"""Which peers may speak for someone else (#411).

Uvicorn's ``ProxyHeadersMiddleware`` rewrites ``request.client`` from
``X-Forwarded-For`` when the immediate peer is trusted, and ignores the header
entirely when it is not. Everything keyed on the client address — rate
limiting, request logs, metrics — depends on getting that trust set right.

It was ``*``, meaning *trust every peer*. Uvicorn's ``_TrustedHosts`` treats
that as "always trust" and then returns the **leftmost** ``X-Forwarded-For``
entry, which is entirely client-supplied. So the address the API believed was
whatever the caller claimed: the per-client rate limit could be evaded by
sending a random value per request, and another client's budget could be
exhausted by naming them.

``*`` was chosen for a real reason — ``X-Forwarded-Proto`` has to be trusted or
Starlette builds ``http://`` redirects behind a TLS-terminating ingress — so the
fix is not to stop trusting proxies but to name which ones.

The default trusts loopback, the private ranges, and 100.64.0.0/10, the shared
range that Azure Container Apps' ingress connects from. Without the last one,
production read no forwarded header at all: every visitor had the ingress's
address, and five sign-ins a minute was the limit for all of them together.

The container is reachable
only through its platform ingress, which connects from inside the environment's
private network, so this keeps the proto fix working while making a forged
header from the public internet inert: an untrusted peer's forwarded headers are
not read at all. Deployments with a different topology should set
``FORWARDED_ALLOW_IPS`` explicitly rather than widening this.

The website is a proxy too, and on some hosts it reaches the API from a public
address that it shares with other customers and that changes. No address list can
name it, so it proves who it is with ``OHM_PROXY_SECRET`` instead (#746).
"""

from __future__ import annotations

import os

#: Loopback, RFC1918 and RFC6598. Not "every peer" — see the module docstring.
DEFAULT_FORWARDED_ALLOW_IPS = (
    "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10"
)


def forwarded_allow_ips() -> str:
    """The peers whose forwarded headers this node will believe.

    ``FORWARDED_ALLOW_IPS`` overrides the default. Setting it to ``*`` is
    supported for a deployment that genuinely fronts every request with a proxy
    it controls, but it means any peer can claim any client address.
    """
    return os.getenv("FORWARDED_ALLOW_IPS") or DEFAULT_FORWARDED_ALLOW_IPS


def website_proxy_secret() -> str:
    """The secret this node shares with its website, or ``""`` if it has none."""
    return os.getenv("OHM_PROXY_SECRET", "").strip()

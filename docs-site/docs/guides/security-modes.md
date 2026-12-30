---
title: Security modes
area: selfhost
surface: selfhost
---

# Security modes

A security mode is the posture your node takes on identity, trust and access.
You choose it with one setting. It changes how long keys live, who may sign up,
whether the node announces itself on the local network, and whether an admin
can ever open someone's private record.

It is separate from two other settings that sound similar:

- **`ENVIRONMENT`** decides whether the node *requires a key to write*. It is
  covered [below](#environment-is-a-different-switch).
- **Matching rigor** is a separate setting about how strictly designs are
  matched. It has nothing to do with this one.

There are three modes. The default is `peacetime`.

| Mode | For | In one line |
|---|---|---|
| `peacetime` | A node in ordinary use | The default. Open signup, normal lifetimes |
| `crisis` | A node serving people where connectivity is poor and help is urgent | Always authenticated, long-lived keys, and a recorded way for an admin to recover someone's work |
| `shielded` | A node whose users need confidentiality, under surveillance | Closed signup, no node-held keys, no announcing itself, short lifetimes, minimal logging |

## Set it

```bash
OHM_SECURITY_MODE=shielded
```

Restart the API for it to take effect. A value that isn't one of the three names
is rejected with `Invalid OHM_SECURITY_MODE '...'; expected peacetime, crisis,
shielded`.

- **Docker Compose** passes everything in `.env` through, so put it there.
- **The installer** fixes its own environment and does not pass this variable.
  Recreate the API container with `-e OHM_SECURITY_MODE=...` added, reusing the
  same data directory and secrets the installer chose.

## Check which one is active

The policy is public. Anyone can read it:

```bash
curl https://your-node.example/v1/api/identity/security-policy
ohm identity security-policy
```

You get the mode and every setting below, plus the registration setting in
force and the node's name. **Settings → Federation** also shows the mode when
[federation](federation.md) is on.

## What changes

| | `peacetime` | `crisis` | `shielded` |
|---|---|---|---|
| **Writes need a key** | Only when `ENVIRONMENT` is not `development` or `test` | Always | Always |
| **Self-service signup** (default) | Open | Open | **Closed** |
| **Self-service key lifetime** | 180 days | 365 days | 30 days |
| **Grant lifetime** (publish grants and the like) | 90 days | 180 days | 7 days |
| **Keys the node holds for a person** | Allowed | Allowed | **Refused** |
| **Announce on the local network** (mDNS) | Yes | Yes | **No** |
| **Log line when the node mints an identity for a person** | Names the DID and account | Names the DID and account | **Says only that one was minted**, at debug level |
| **Client addresses in the API's own log** | Written | Written | **Left out** |
| **The identity directory lists** | Every entry | Every entry | **Only entries with a verified domain** |
| **Admin break-glass** | No | **Yes** | No |
| **Password sign-in over plain HTTP** | Allowed | Allowed | **Refused** |
| **Self-service recovery** | Available | Available | **Unavailable** |

Granting `coordinate` lasts 180 days in every mode.

A few of these deserve a sentence.

**Signup.** The table shows the default. Whether visitors can register is a
setting you store, and it overrides the mode: you can open signup on a shielded
node, or close it on a peacetime one. See
[Manage people](manage-people.md#who-may-join).

**Keys the node holds.** Registering gives a person an identity, and the node
keeps its key for them. That is convenient and it is a risk under surveillance,
so a `shielded` node refuses to mint one unless you have set registration to
`open`, and says `Custodial identity minting is disabled under the active
security mode; bring your own key or switch mode`.

**Password sign-in.** On a `shielded` node, signing in with a username and
password over plain HTTP is refused with `Password sign-in requires HTTPS while
this node is shielded.` Put the node behind TLS first.

**Break-glass.** Admins do not read private records, in any mode. In `crisis` an
admin can open a single private design or facility by id, but must state a
reason, and the node writes an `admin_access` record naming the admin, the
record and the reason. The record's owner can see it. If the node holds no
identity to sign that record with, it refuses, because the record of the access
is the condition of making it. In every other mode the route answers `403`:
`Break-glass access is disabled in <mode> mode; an admin does not read private
records`. See [roles and permissions](roles-and-permissions.md).

**What the policy reports but does not act on.** The policy output also lists a
`trust_bootstrap` value, a `recovery` value and an `anonymous_submission_allowed`
flag. They are part of the preset and the API and CLI show them, but nothing else
in the node reads them yet, so changing mode does not change behaviour through
them. (Self-service recovery follows the mode, as the table says. Neither the
`recovery` value nor your signup setting changes it.)

## `ENVIRONMENT` is a different switch

`ENVIRONMENT` is about whether this is a real deployment.

- `development` and `test` are relaxed. In `peacetime`, anonymous callers can
  write.
- **Any other value is treated as production**, including a typo. The node fails
  closed.
- If `ENVIRONMENT` is not set at all, the node runs as `development`.

The installer sets `ENVIRONMENT=production`. Docker Compose does not: it
defaults to `development`, so add `ENVIRONMENT=production` to `.env` before the
node is reachable by anyone else. See
[Run your own node](run-your-own-node.md#before-anyone-else-can-reach-it).

`crisis` and `shielded` ignore `ENVIRONMENT` for writes. They always require a
key.

## Settings that go with it

| Setting | What to know |
|---|---|
| `API_KEYS` | Comma-separated operator keys, each with admin rights. A production node started without any logs `API_KEYS not set in production. API authentication is disabled.` and carries on |
| `AUTH_MODE` | Where keys are looked up: `env`, `storage` or `hybrid`. Defaults to `hybrid` |
| `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`, or `OHM_ENCRYPTION_KEY` | Encrypt stored credentials and members' signing keys. Back them up. A production node needs them. See [below](#startup-errors) |
| `CORS_ORIGINS` | Which web origins may call the API from a browser. Unset in production means none, with a warning. **Compose sets it to `*` unless you override it** |
| `FORWARDED_ALLOW_IPS` | Which proxies the API trusts for the client address. Defaults to loopback, private and shared (`100.64.0.0/10`) addresses. If the log shows the same `client_ip` for everyone, add your proxy here: until you do, all visitors share one request limit. Your value replaces the default, so list every proxy |
| `OHM_PROXY_SECRET` | Lets the API recognise your website when the two are on separate hosts. See [below](#when-the-website-reaches-the-api-over-the-internet) |

The older `LLM_ENCRYPTION_*` names still work and log a deprecation warning.

## When the website reaches the API over the internet

The API limits sign-ins, sign-ups and recoveries by the visitor's network address.
If your website calls the API at a public address, as it does on Azure Container
Apps, the API sees the website's address instead. All its visitors then share one
limit, and a few people signing in during the same minute can lock each other out.

Installs from the installer or Compose don't need this: the website and API share
a private network there.

To give each visitor their own limit:

1. Make a secret: `openssl rand -hex 32`
2. Set `OHM_PROXY_SECRET` to that value on the API **and** on the website, then
   restart both. Store it the way you store your other secrets.
3. Sign in through the website, then look at the API's log. `client_ip` should be
   your own public address. (A `shielded` node leaves it out.)

Set it only if a proxy or platform ingress sits in front of the website and adds
the visitor's address to `X-Forwarded-For`. Without one, visitors could choose the
address the API sees.

To change the secret, set the new value on both and restart them. While the two
differ, sign-in keeps working and visitors share a limit again. The API logs one
warning naming `OHM_PROXY_SECRET`.

## Startup errors

Messages you will want to search for when a node won't start, or won't take a
setting.

| You see | It means |
|---|---|
| `Invalid OHM_SECURITY_MODE '...'; expected peacetime, crisis, shielded` | The mode is misspelt |
| `Invalid production configuration: ...` | Storage is set up wrongly for a production node, for example Azure without its account and container |
| `OHM_ENCRYPTION_SALT and OHM_ENCRYPTION_PASSWORD must be set in production.` | A production node has no encryption secrets |
| `Default encryption credentials cannot be used in production.` | The secrets are still the development defaults |
| `Refusing to store LLM credentials under default encryption keys.` | You tried to save a provider key with default secrets |

## Choosing

- **Running it for yourself or a team you know:** `peacetime`, with
  `ENVIRONMENT=production` and an `API_KEYS` value.
- **Serving a community where an operator may need to recover someone's work:**
  `crisis`. Accept that break-glass exists, and that it leaves a trace.
- **Anyone's safety depends on the node not leaking who uses it:** `shielded`,
  behind TLS, with signup closed and every account vetted by hand.

Changing mode later is fine. It changes the rules going forward. Keys and grants
already issued keep the lifetime they were given.

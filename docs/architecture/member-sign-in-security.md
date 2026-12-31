# Member sign-in: security design

## Status

Accepted, 2026-11-01, after review. Implemented (#570, #571). The sections below are that design. "What exists today" describes the node before the change.

## Date

2026-11-01

## Scope

How [member sign-in](member-sign-in-adr.md) is made safe: the session, its
cookie, CSRF protection, password storage, login rate limiting, and how a route
authorises a request identically whether it carries a cookie or a Bearer token.
The ADR decided *what*; this decides *how*, and is what #570's "security design
reviewed and approved" criterion refers to.

## What exists today

- Requests authenticate only with `Authorization: Bearer`. API keys are 32
  random bytes, stored as a SHA-256 digest under `auth/api-keys/` with a digest
  index, and checked with a constant-time compare. Keys can expire and be
  revoked.
  A revocation is also stored on its own under `auth/revocations/`, and wins over
  the key's record, so a request already in progress cannot undo it.
- Recovery codes use the same generator and digest scheme. Redeeming one
  revokes every key on the account and issues a new code.
- Rate limits are in-process and keyed by client IP. `register` allows 10 per
  minute and `recover` 5 per minute. Client IP is trusted only from loopback,
  private-range and Azure ingress proxies (`FORWARDED_ALLOW_IPS`), and from a
  website that sends the shared `OHM_PROXY_SECRET`.
- The UI reaches the API on its own origin through the Next.js `/v1` proxy.
  Default installs serve plain HTTP on a LAN address. TLS, where present, ends
  at a platform ingress.
- No cookies, and no CSRF handling.

## Decisions

### 1. A session is a server-side record, and the cookie is an opaque handle

Signing in creates a **session credential**: 32 random bytes, stored like an API
key, as a SHA-256 digest with a digest index, plus `account_id`, `created_at`,
`last_seen_at`, an idle expiry and an absolute expiry. The cookie holds the raw
value; the node holds only the digest.

It reuses the API-key store with `kind: "session"` rather than adding a third
credential store. Revoking everything on an account, as recovery already does,
then ends that account's sessions too, with no extra code. It is not a signed
token such as a JWT: a server-side record can be revoked at once and leaks
nothing if read.

Each credential is accepted only through its own channel: a session only from
the cookie, an API key only from the `Authorization` header. A session value
pasted into the CLI is refused, so the two classes cannot be confused.

**Lifetime.** A session expires after 30 days without use, and in any case 90
days after sign-in. `last_seen_at` is written at most once an hour, so reads do
not turn into writes. In shielded mode the cookie has no `Max-Age`, so it ends
with the browser session, and the absolute limit follows the policy's
`key_ttl_days`.

**Disabled accounts.** Validation checks `Account.disabled` for sessions and for
keys, and refuses both if the account cannot be read. The keys are not revoked. The
root account and the last account with admin access cannot be disabled.

### 2. Cookie attributes

| Attribute | Value | Why |
|---|---|---|
| Name | `__Host-ohm_session` over HTTPS; `ohm_session` over HTTP | The `__Host-` prefix forbids `Domain` and requires `Secure` and `Path=/`, so a sibling subdomain cannot set or shadow it. Browsers reject the prefix without `Secure`, so plain HTTP uses the bare name. |
| `HttpOnly` | always | Script cannot read the credential, so a cross-site scripting bug cannot steal it. |
| `Secure` | when the request scheme is `https` | The scheme comes from the trusted `X-Forwarded-Proto`, the same source HSTS uses. On plain HTTP, `Secure` would stop the browser storing the cookie at all. |
| `SameSite` | `Lax` | The browser does not send it on cross-site `POST`, `PUT` or `DELETE`, but still sends it when someone follows a link into the node. `Strict` would sign a member out every time they arrive from elsewhere. |
| `Path` | `/` | It covers both the UI and `/v1`. |
| `Domain` | never set | A host-only cookie never reaches other subdomains. |
| `Max-Age` | 90 days (none in shielded mode) | This is the absolute lifetime. The idle limit is enforced on the server. |

**Plain HTTP.** On a LAN node without TLS, the cookie travels in clear, exactly
as a Bearer token does today. Peacetime and default modes accept this, and the
sign-in page says the connection is not encrypted. **Shielded mode refuses
password sign-in over plain HTTP.**

**The `/v1` proxy.** `frontend/app/v1/[...path]/route.ts` copies upstream
response headers with `Headers.set`, which keeps only the last `Set-Cookie`.
Sign-in sets two cookies, the session and the CSRF token below, so the proxy
must append each `Set-Cookie` (`getSetCookie()`). This is part of #570, with a
test.

### 3. CSRF protection

Only requests authenticated by the cookie need it. A Bearer token is never
attached automatically by the browser, so Bearer requests are exempt.

For a cookie-authenticated `POST`, `PUT`, `PATCH` or `DELETE`, the server
requires both of these:

1. **A token bound to the session.** Signing in also issues a CSRF token: random,
   with its digest stored on the session record. It is delivered in a readable
   cookie, `ohm_csrf` (`__Host-ohm_csrf` over HTTPS), with `SameSite=Strict`
   and without `HttpOnly`. The frontend echoes it in an `X-OHM-CSRF` header.
   The server compares the header with **the session's stored digest**, not
   with the cookie. A planted cookie therefore does not pass, because it is not
   the token issued to this session.
2. **A same-origin check.** If an `Origin` header is present, it must be the
   node's own origin or one in the CORS allowlist. Otherwise the request is
   refused with 403, before any work is done.

`SameSite=Lax` already stops most cross-site forgery in current browsers. The
token covers older browsers and attacks from a sibling subdomain, which counts
as same-site.

**Sign-in forgery.** `login`, `register` and `recover` set a session, so a
forged form could sign a victim into the attacker's account. Those three
endpoints apply the same-origin check even though no session exists yet.

**Credentialed CORS** stays as it is: allowed only for a named origin list,
never for `*`. Even an allowed origin cannot read this node's `ohm_csrf`
cookie, so it cannot make a cookie-authenticated write.

### 4. Password storage and policy

**Hashing: Argon2id** through `argon2-cffi`, a new dependency (prebuilt wheels
exist for x86-64 and ARM). Parameters follow the OWASP minimum: 19 MiB memory,
2 iterations, parallelism 1. That is small enough for a Raspberry Pi to handle
several sign-ins at once. The parameters are stored in the hash string, and a
successful sign-in rehashes when they have since been raised. The hash lives on
the account record under `auth/`.

*Alternative, if a new dependency is unwelcome:* bcrypt, already used for
legacy API keys, at cost 12. It truncates input at 72 bytes, which the length
limit below must then respect.

**Policy**, following NIST SP 800-63B:
- at least 10 characters and at most 256;
- no composition rules, such as requiring a digit or a symbol;
- refused if it equals the username or the display name;
- refused if it is on a list of common passwords, whatever its capitals.

The list ships with OHM (`src/core/auth/common_passwords.txt`), because field nodes
are often offline and cannot look one up. It is the 142,493 entries of 10 characters
or more among the million most common in a public study of leaked credentials. Its
source and licence are in the file beside it. The rules apply when a password is
set. One already in use is never checked, so nobody is locked out by them.

**Usernames:**
- normalised with NFKC, then lower-cased;
- 3 to 32 characters from `a-z`, `0-9`, `.`, `_` and `-`;
- unique per node, through an index at `auth/usernames/{username}.json`.

The object store has no "create only if absent" write. Within one process, a
lock serialises creation, and the index is read back after writing to confirm
it names the new account. **Two replicas could still race.** Single-replica
nodes, which is every install today, are safe. Shared state for multi-replica
nodes is tracked in #414.

### 5. Login rate limiting and failure responses

- **Per IP:** `login` joins `SENSITIVE_PATH_LIMITS` at 5 a minute, alongside
  `register` (10) and `recover` (5). `password` has 5 too.
- **Per username:** after 5 failures within 15 minutes, that username accepts
  one attempt a minute, from any IP, until 15 minutes pass with no failure.
  A wrong current password, when changing it, counts as one of the failures.
  This is a slowdown, not a lockout. A lockout would let anyone keep a member
  out by failing on purpose.
- **One answer for every failure:** "Username or password is incorrect.",
  whether the username exists or not. For an unknown username the server still
  runs an Argon2 verify against a fixed dummy hash, so the response time does
  not reveal which usernames exist. Registration necessarily reveals that a
  username is taken; its per-IP limit bounds enumeration.

These counters are per process, like the existing limits. Several workers
multiply the allowance, and a restart resets it. Both are documented today in
`security-modes.md`; shared counters come with #414.

### 6. Session lifecycle

| Event | Effect |
|---|---|
| Sign in | A new session and a new CSRF token, every time. A session value is never reused across sign-ins, so session fixation does not apply. |
| Sign out (`POST /api/identity/logout`) | Deletes the session record and expires both cookies. It needs the CSRF token. |
| Recover (sets a new password, #571) | Revokes every session and API key on the account, issues a new recovery code, and signs in on this device. |
| Change password (`POST /api/identity/password`) | Asks for the current password. Revokes every other session on the account. API keys and the recovery code are left alone. A wrong password answers 403, because the web app takes a 401 to mean the session has ended. |
| Account disabled | Every session is refused from the next request on. |
| Idle 30 days, or 90 days since sign-in | Refused; the UI shows the sign-in page. |

### 7. One authorisation rule for cookie and Bearer

There is one resolver, used by `get_current_user`, `get_optional_user`,
`get_viewer` and `require_permission`:

1. If an `Authorization` header is present, it decides, and any cookie is
   ignored. An invalid header behaves as it does today: 401, or anonymous for
   `get_viewer`.
2. Otherwise, the session cookie is used. For an unsafe method, the CSRF check
   in §3 runs here, so no route can forget it.
3. Both paths produce the same `AuthenticatedUser` (account, DID, permissions).
   Everything downstream, including `viewer_scope`, `require_ownership` and
   `can_read`, sees no difference.

**Permissions.** A session carries `read` and `write`, the same as a
self-registered API key. An admin's session carries `admin` too, but only while
it is unlocked (§7a).

**The auth ratchet** (`tests/parity/test_auth_ratchet.py`) needs no new
dependency names, because the existing dependencies gain cookie support. `login`
joins `register` and `recover` in `ANONYMOUS_BY_DESIGN`.

**Parity test.** One parametrised test runs a representative route set under
both mechanisms and asserts identical outcomes: an anonymous read, an owned
write, another user's write (403), a private read by a non-owner (404) and an
admin route (403 for a member's session). A further test asserts that a cookie write
without the CSRF header is refused, and that the same write with a Bearer
token is not affected.

### 7a. Admin in a browser session

An admin is an account with a role, stored on its own in
`auth/admins/{account_id}.json` (`src/core/auth/admin_role.py`). The role alone
gives nothing. Entering the password marks **that session** as unlocked on the
server, and only then does it carry `admin`.

| Event | What happens |
|---|---|
| 30 minutes without an admin request | Locks. Being signed in, reading and ordinary writes do not count. |
| 4 hours after the password | Locks, however busy. |
| **Lock now**, or signing out | Locks at once. |
| Role removed, or account disabled | Admin ends on the next request. Admin keys on the account are revoked. |
| Role given back | Still locked: an unlock from before the role was given does not count. |

- Giving or removing the role needs a password entered in the last 5 minutes
  (`require_recent_admin`). A request with an admin key is exempt: it has no
  password.
- A wrong password answers `403`, never `401`, which the web app reads as the
  session having ended. It counts towards the same per-username slowdown as
  sign-in, and the endpoint has its own per-address limit.
- A locked admin gets `403` with the reason `admin_password_needed`. The web app
  asks for the password and sends the same request again.
- A capability grant never carries `admin`, or a member's session would have admin
  access with no password entered. Grants from before 0.20.0 that name it are listed
  to admins (`lost_admin_grant` on `GET /api/identity/accounts`) and logged by
  account ID at startup, and never turned into the role.
- An unlocked session cannot create an admin key, which would outlive the lock.
- Taking a role or an unlock away is a write and never a delete, because storage
  answers a failed delete the same way as a missing object. Neither is a field on
  the account or session, where a save already in progress would restore it.
- Every grant, removal, unlock, lock and refusal is logged by account ID.

**Why this changed.** Until 0.20.0 a session never held admin, so that a script
injected into a page could not reach admin routes. In practice admins pasted the
admin key into the page, where such a script could copy it and use it from
anywhere, for good. An unlocked session can be misused only from that browser and
only until it locks. A script running in the page while it is unlocked can still
act as an admin, so a Content Security Policy remains worth having.

### 7b. Setup and reset links

An admin can let one person choose how they sign in: a new person, or a member who
has lost both password and recovery code. It is one mechanism (`src/core/auth/setup_links.py`)
with two uses. Which one applies is read from the account when the link is opened: an
account with no username is set up, one with a username is reset.

- **The secret** is 32 random bytes. Only its digest is stored, in
  `auth/setup-links/{account_id}.json`, so an account has at most one link and a new one
  replaces it.
- **It sits after the `#`** in `/setup#...`. Browsers do not send that part, so it is in no
  request log. The page sends it in a request body, and never writes it to storage.
- **It works once**, expires (7 days for setup, 1 for reset, 30 at most) and can be
  revoked. It is marked used last, so a refused or broken attempt can be repeated.
- **Creating one changes nothing on the account.** It needs an admin password entered in
  the last 5 minutes (`require_recent_admin`), or an admin key. Coordinators cannot.
- **The first admin** gets a link too (`first_admin`, or `--admin` on the command line).
  The account gets the role when the link is **used**, never before. The node refuses to make
  one once anybody holds the role, so a reinstall gives nobody a new way in, and asking again
  replaces the link rather than adding an account. It lasts 1 day. The installer prints it in
  place of the admin key, which stays in the secrets file.
- **A setup link** keeps the keys and records the account has. **A reset link** revokes
  every session and key and issues a new recovery code, as recovery does.
- The person's identity is made when they use the link, not before.
- Links ignore the registration setting. In shielded mode they need HTTPS, like any form
  that takes a password.
- `check` and `use` each allow 10 requests a minute from one address.

**What an admin gains.** With a reset link an admin can take over a member's account and
read its private records, which the role alone does not allow. Anyone who can write to the
node's storage could already do this. The defence is that it shows: the member's password
stops working, the account page lists when links were used and which admin made each (a later
link does not clear the list), and the log records it.

### 8. Registration and the API

- `POST /api/identity/register` takes `username`, `password` and
  `display_name`. It sets the session cookies, returns the recovery code, and
  returns **no API token**. The token moves to Settings (#571).
- `POST /api/identity/login` takes `{username, password}`, sets the cookies,
  and returns the same identity body as `whoami`.
- The CLI keeps Bearer tokens. `ohm identity register` without a password keeps
  today's behaviour, returning a token, for one release.
- Browsers that hold a token from an earlier signup keep working. The token
  stays valid until it expires, and the UI prefers the session once one exists.

### 9. Not in scope

- Passkeys: a later, second method (ADR).
- Email: there is none. Recovery codes are the reset path, and a link from an admin (§7b)
  is the one behind it.
- Content Security Policy: it would limit what a cross-site scripting bug can
  do once running, which `HttpOnly` does not. It deserves its own issue.
- Shared rate-limit state across replicas: #414.

## Decided in review

1. **Admin in the browser:** admin stays Bearer-only. *Reversed in 0.20.0:* a
   session carries admin while the admin role is unlocked (§7a).
2. **CLI registration:** password-less `register` (token only) is kept for one
   release, then removed.
3. **Hash:** Argon2id via `argon2-cffi`.
4. **Plain HTTP:** password sign-in is allowed outside shielded mode, with a
   visible warning; shielded mode refuses it.

## Related

- [Member sign-in ADR](member-sign-in-adr.md)
- [Identity model](identity-model.md)
- [Security modes](security-modes.md)
- [Route authorisation](route-authorization.md)

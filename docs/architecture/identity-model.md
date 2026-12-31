# Identity Model

!!! tip "Operator how-to"
    For bootstrap, accounts, keys, and the Settings UI, see the live API at
    **`/v1/docs`** and the product guide
    [`docs-site/docs/guides/use-the-api.md`](../../docs-site/docs/guides/use-the-api.md).
    This page documents the trust model and the pieces that ship today
    (identities, grants, provenance, visibility, space claims, and attestations).

OHM's authorization is **offline-first and federation-ready**. It rests on three
concepts with three different lifetimes. This page documents the pieces that ship
today (identities, grants, provenance, visibility, space claims, and attestations).

| Layer | What it is | Lifetime | Bound to |
|---|---|---|---|
| **Identity** | An Ed25519 `did:key` | Permanent (rotatable, never expires) | a person, space, or node |
| **Capability grant** | A signed, forward-looking *permission* | Short-lived, renewable | a subject identity + scope |
| **Attestation** | A signed, backward-looking *fact* | Durable | a subject identity (+ optional content hash) |

Everything is verifiable **offline**: a grant is checked by verifying an Ed25519
signature against the issuer's DID — no network, no central authority.

## Identities

An identity is a keypair whose public half is encoded as a
[`did:key`](https://w3c-ccg.github.io/did-key-spec/) (the same primitive the
federation node uses). Identities are minted for an **account** (person or space;
a [script](#scripts) has none)
and are **custodial** at first — the node holds the private key on the owner's
behalf until they claim it.

- A private key is **never in the object store unencrypted, and never federated**.
  People's and organisations' keys are in the object store
  (`identity/keys/<did>.json`), encrypted with the node's `OHM_ENCRYPTION_*`
  secret; `identity/by-account/<account>.json` names the identity an account acts
  as. They were files on the server's disk until 0.18.2, which every replaced
  server lost without saying so. A key that is held but cannot be decrypted is
  never replaced automatically, because putting the secret back restores it.
- A node with no secret of its own keeps those keys as plaintext files under
  `OHM_FEDERATION_DATA_DIR/identities/`, and the node's own federation identity is
  always a file there. When that directory lies inside a local object root (compose
  does this), the local provider neither lists it nor accepts any key naming it
  (`src/core/storage/node_local.py`, #530). The files are written `0600` inside a
  `0700` directory: *not encrypted*, but not readable by anyone with a shell on the
  host.
- **Rotation** mints a fresh keypair and records a signed `IdentityLink`
  (`from_did → to_did`, signed by the *old* key) so reputation follows the chain
  rather than a single key. The account acts as the new identity from then on.
  Records stay theirs, but grants, affiliations and organisation claims name a DID
  exactly, so those made to the old one must be made again.

```bash
ohm identity identities create --account-id <uuid> --kind person --name "Ada"
ohm identity identities show did:key:z...
ohm identity identities rotate did:key:z...
```

## Capability grants

A grant is a signed statement: *"issuer_did says subject_did may do
&lt;permissions&gt; on &lt;scope&gt; until expires_at."*

- **Scope** is versioned — `{kind, target, v}` — where `kind` is one of
  `node` / `space` / `pool` / `record`. An **unknown scope kind denies all**
  (fail closed).
- **Permissions** reuse the base vocabulary (`read` / `write` / `domain:x`) plus
  richer verbs (`publish` / `certify` / `moderate` / `own` / `coordinate`).
  Verbs a node does not understand are dropped at resolution.
- **Never `admin`**, in the permissions or the floor. Issuing one is refused with
  `409`, and `admin` in a grant from before 0.20.0 is dropped at resolution, whoever
  signed it. The rest of that grant still counts. A person becomes an admin only
  through [the role on their account](member-sign-in-security.md#7a-admin-in-a-browser-session).
- **`coarse_floor`** is a subset of the base vocabulary that is honored even by a
  node unaware of the richer verbs — the guaranteed minimum.
- **Expiry, not revocation lists.** Grants are short-lived and renewed by
  re-contacting the issuer, so an offline network "revokes" simply by letting a
  grant lapse.

```bash
ohm identity grants issue --subject-did did:key:z... \
    --permission write --scope-kind node --scope-target did:key:z<node> --ttl-days 90
ohm identity grants list --subject-did did:key:z...
ohm identity grants revoke <grant_id>
```

### How a grant is honored (resolution)

`resolve_capabilities(subject_did, scope)` unions the effective permissions of
every matching grant that passes all of:

1. **Signature** verifies against `issuer_did`'s public key.
2. **Time window** — `not_before ≤ now < expires_at`.
3. **Scope kind is known** — otherwise the grant contributes nothing.
4. **Scope matches** the requested scope (`kind` + `target` + `v`).
5. **Issuer is trusted** — for now, the local node identity, or a *self-asserted*
   issuer (`issuer == subject`, the isolated-edge bootstrap case, honored locally
   but carrying no global weight until a peer endorses it).
6. Effective permissions = known verbs from `permissions` ∪ `coarse_floor`.

## Record provenance

Where identities and grants answer *"who may write?"*, **provenance** answers
*"who made this record?"* — the authorship/publication facts attached to an OKH
manifest or OKW facility.

- **`Credit`** attributes one contributor by either a `subject_did` *or* a
  claimable `external_id` (e.g. `orcid:0000-…`, `name:Jane Doe`) — exactly one of
  the two. An unclaimed external credit can be bound to a real DID later.
- A record's provenance carries `authored_by[]`, `published_by` (a DID), and
  `on_behalf_of` (a space DID). The **publisher** signs it. `on_behalf_of` is
  accepted only when the caller holds a current affiliation to that
  organisation, and the organisation's key is not used to sign the claim.
  The organisation's admin issues that grant, and renews or revokes it. Its
  lifetime is the security mode's grant lifetime. A member with one affiliation
  publishes new records for that organisation unless they choose otherwise.
  The owner of an existing record can add or remove that organisation later,
  from the record, the account page, or `ohm okh attribute` / `ohm okw attribute`.
  Removing it does not require the grant still be current. The content hash
  does not change.
- Provenance lives in its **own store** keyed by record id, deliberately *outside*
  the manifest, so it never enters the design **content hash** — the same design
  published by two people still deduplicates.

On create, the API stamps provenance from the authenticated subject. `--author`
overrides the author. `--on-behalf-of` is accepted only for an organisation the
caller is currently affiliated with. Read it back per record:

```bash
# create attributes to the caller by default; override with flags
ohm okh create my-design.okh.json --author did:key:z… --on-behalf-of did:key:z…
ohm okw create my-lab.okw.json --author orcid:0000-0001-…

ohm okh provenance <manifest_id>
ohm okw provenance <facility_id>
```

**Across federation**, provenance rides the **node-signed catalog record** (not
the manifest, so it never enters the content hash). On ingest a peer verifies the
author's signature when the claim is signed — a *signed-but-invalid* claim is
rejected, an unsigned claim is relayed as an unverified assertion — then re-stamps
it into its own provenance plane. So a design authored by user U at node A shows U
as author after syncing to node B. A design published for an organisation still
names that organisation. The receiving node checks that organisation's evidence
chain offline: the space claim, the admin's publish grant to the member, and
the member's signature, at the time the member signed. A chain that holds is
`organisation_verified`. A missing, tampered, or expired-at-signing chain, or
one issued by someone who is not the claimed admin, is kept and shown as
unverified — this node could not check. A grant that has since lapsed does not
unset a chain that held when the record was signed. `ohm okh provenance` and
`ohm okw provenance` report the verdict, and so does the record. A collection
zip carries the same provenance, including the evidence chain, beside the
manifest. Visibility is not in the archive: `ohm okh import-collection`
restamps the receiving node's default, and a zip written before provenance
was carried still imports.

## Record visibility (share policy)

Where provenance answers *"who made this?"*, **visibility** answers *"how far may
it leave this node?"* — local publishing policy, also in its own store (out of the
content hash). It is **not** federated: a receiving node decides what to re-share.

| Level | In federation catalog? |
|---|---|
| `private` | No (create default) |
| `members` | No — visible to every account signed in to this node ([ADR](members-visibility-adr.md)) |
| `followers` | Yes (peers that sync from this node) |
| `public` | Yes (same catalog filter today; reserved for registry listing later) |

Pre-Slice-4 records with no visibility object are treated as `followers` so existing
catalogs do not empty. Matching follows the same rule: a private facility is a
candidate only in its owner's matches. New creates stamp `private` — promote explicitly to share:

```bash
ohm okh visibility set <manifest_id> public
ohm okh visibility show <manifest_id>
ohm okw visibility set <facility_id> followers
ohm okw disclosure show <facility_id>
ohm okw disclosure set <facility_id> followers identity location
ohm okw disclosure preview <facility_id> followers
```

Only the record's creator may change its visibility or disclosure — anyone else,
admins included, gets 403. Reads by id follow the list rule: a caller who
would not see the record in a list gets 404 for it, for its visibility, and
from every route that loads it by id (from-storage, harvest, package build,
match), so the response does not confirm that it exists.

OKW federation additionally applies **disclosure profiles** (field groups:
`identity`, `location`, `equipment`, `operations`, `supply`) per audience
(`followers` / `public`). Defaults are fail-closed (identity only). Preview the
projection with `GET /api/okw/{id}/disclosure/preview` (or the CLI above) before
promoting visibility — `exported` is false while the facility remains `private`.
See [federation-infra — OKW catalog](../ops/federation-infra.md).

## Registering on a node

A node operator is not the only way to become someone on a node. `POST
/api/identity/register` is unauthenticated and mints an account, a person DID and
a first key in one call:

```bash
ohm identity register --display-name "Ada Lovelace"
```

The issued key carries `read` and `write` and **never** `admin`. The token is
returned once and is not recoverable. Who may register is a value the operator
stores: `open`, `invite`, or `closed` (`ohm identity registration --set`, or
`PUT /api/identity/registration`). Unset, peacetime and crisis are open and
shielded is closed, which is what `open_registration` reports. A stored value
overrides the mode, including opening registration on a shielded node. `open`
needs no link. `invite` accepts a signup only with a valid invite. `closed`
refuses signup even when the request carries one. An admin or a coordinator
mints the link (`ohm identity invite mint`). The website form reached from
that link names the node and its operator.

This is what keeps a well-known node from being a structurally special one: any
node that accepts registrations is as good a place to start as any other.

## Scripts

A script is an account of kind `service` with one key (`/api/identity/scripts`,
`ohm identity scripts`). Its records belong to the account, so replacing the key loses
nothing, and two scripts cannot change each other's.

- **It has no DID**, and none can be minted for it. Grants, coordination, affiliation and
  organisation claims all name a DID, so it can hold none of them. Its records carry its
  account id and are published unsigned.
- **It has no password**, so it cannot sign in, and cannot be an admin. `POST /keys` refuses
  to make a key for one, so it can never hold `admin` either.
- **Its key cannot create or renew keys.** Otherwise a leaked or read-only key could make
  itself another that outlives its expiry and its replacement.
- **It is not a member**: `member_account_ids()` and the member list take `person` accounts
  only.
- `key_ttl_days` is the longest its key can last, whoever adds it.
- 0.19 does not know the kind. After going back to it, listing accounts leaves scripts out and
  their keys are refused, until the node is upgraded again.

## Managing your own keys

Key operations are scoped to the caller rather than gated on `admin` — the same
scoping move records got, applied to the identity plane. An admin's node-wide
view is unchanged; what changed is that an ordinary person has one at all.

```bash
ohm identity keys create --name laptop-cli   # a second key, for another device
ohm identity keys list                        # yours, or all of them as admin
ohm identity keys revoke <key_id>             # yours only
ohm identity keys revoke-others               # everything but the key in use
ohm identity keys renew <key_id>              # same token, later expiry
```

A key belonging to someone else is refused exactly as a key that does not exist
is, so the error cannot be used to discover which key ids are real. A key minted
without an operator in the loop can never carry `admin`, whoever mints it.

**Self-service keys expire.** `key_ttl_days` is 180 in peacetime, 365 in crisis
(offline grace) and 30 under shielded. The ADR's revocation-by-expiry story
covered capability *grants*; this extends it to the credential that actually
authenticates a request, so an abandoned key stops working on its own. It applies
to every key a non-admin gets: at registration, by recovery, and those they create.
They can ask for a shorter life, and a longer one is refused. A key an admin creates
has no expiry unless they set one. Renewal
keeps the same token, so nothing has to be re-pasted where it is already stored.

## Staying signed in

Two kinds of browser session, decided by how the session *began* rather than by
what it can do:

| Began as | Lives in | Survives the tab |
|---|---|---|
| minted — issued at registration or recovery | `localStorage` | yes |
| pasted — an existing key entered in Settings | `sessionStorage` | no |

A pasted key wins inside the tab it was pasted into, and signing out clears
both. The token is never in both stores at once, so signing out of one cannot
leave the other holding a live credential.

Persisting a credential means an XSS reads it for as long as it is valid, which
on its own is a bad trade. It is acceptable here only because the other two
pieces landed first: these keys **expire**, and their owner can **revoke** them
without finding an operator. Persistence, expiry and revocation are one package
— shipping the first without the other two would be the wrong call.

## Losing your key

Registration issues a **recovery code** alongside the token, shown once and
stored only as a hash:

```bash
ohm identity recover --code <the code you saved>
```

Redeeming it returns a working key on the **same account and the same DID**, so
the records that identity owns become visible again — the DID is what ownership
keys on, so recovery that minted a new identity would be no recovery at all.

Someone who still knows their password does not need the code: `ohm identity
password`, or the account page, changes it and leaves the code and the keys alone.

Three properties worth knowing, because they are deliberate:

- **It revokes the account's other keys.** The code serves "I lost my token" and
  "my token leaked" equally, and both want the old keys dead.
- **It is single-use**, and issues a replacement. Whoever holds the code
  controls the account, so keep it where you keep passwords — not in a browser.
- **It never grants `admin`.** A recovered key carries `read` and `write`
  whatever the account held before: a way back in, never a way up.

Shielded mode refuses self-service recovery. Registration is a separate
setting: a stored `open` or `invite` still lets people join a shielded node.

Guessing is not what the rate limit on this endpoint defends against: the code
is 256 bits of CSPRNG output, the same generator as an API token. The limit
bounds the cost of hammering the endpoint and makes a sustained attempt visible.


## What an operator can see

An admin's record scope is identical to any other user's: they do not read
private records. The replacement is an **inventory** — ids, owning DID and
account, visibility, size and last-write, for every record on the node:

```bash
ohm okh inventory
ohm okw inventory
```

No field is derived from manifest content, and that includes the title: a title
states intent, and intent is most of what a private draft is. Deletion works on
an id, so takedown never requires reading.

That is enough for every operator task. Storage migration and orphan cleanup
need ids and sizes; support needs an owner and a visibility; abuse handling
needs an id and a delete. Moderating *submitted* records is a different plane
(Slice M) where reading is the point.

> **This is an interface boundary, not encryption at rest.** Manifests are
> stored as plaintext JSON, so anyone with access to the object store can read
> them. What this stops is incidental browsing, and it means a leaked admin
> *key* is no longer a whole-node content leak. It does not protect a user from
> the operator of the node they chose, and it should not be described as if it
> does.

## Break glass

An admin does not read private records. Crisis mode adds one exception, and it
is deliberately expensive to use rather than impossible — that is when an
operator may genuinely need to recover someone's work for them.

```
POST /api/okh|okw/{id}/break-glass   { "reason": "..." }
```

- **Crisis only.** Peacetime and shielded refuse and name the active mode.
- **A reason is mandatory** and has to be a sentence. It is shown to the person
  whose record was read, so a formality would insult them.
- **Every access is recorded** as an `admin_access` attestation naming the
  reader, the record and the reason. Its **subject is the record's owner**, so
  it appears in their own attestation list — reading attestations is scoped to
  their subject rather than admin-only, because an accounting the subject
  cannot read is not an accounting.
- **No accounting, no access.** A node with no signing identity cannot record
  the access, so it refuses to make it. The record is the condition of the read,
  not a side effect of it.
- **Nothing standing is granted.** An admin's list scope is unchanged; this
  reads one record, once, on the record.

There is deliberately no `admin_reads_private` setting. A knob turns a norm into
a setting, and settings drift to whatever is convenient. The cost of reading is
the admin's anonymity, not the user's privacy.

## Who can see a record

Record lists are scoped to the caller. Ownership keys on the creator's **subject
DID** (`ohm_created_by_did` on the stored record), falling back to account
attribution for environment-configured keys and for records written before
per-viewer scoping existed.

| Caller | Sees |
|---|---|
| anonymous | shareable only (`followers`, `public`) |
| authenticated | shareable + their own, whatever its visibility |
| **admin** | **exactly the same as any authenticated user** |

`admin` deliberately buys nothing here. An operator enumerates and deletes
records through the inventory surface without reading private ones, and in
crisis mode may break glass on a single record, which is recorded as an
attestation the record's owner can see.

A key rotation does not cost you your records: the check walks the rotation
chain, so a rotated identity still owns what the DID it superseded created.

> **What this boundary is.** It is an *interface* boundary, not encryption at
> rest. Manifests are stored as plaintext JSON, so anyone with access to the
> object store can read them. It stops incidental browsing and means a leaked
> admin key is no longer a whole-node content leak; it does not protect a user
> from the operator of the node they chose.

## Relationship to API keys

API keys are unchanged and still work: a key's permission list acts as an
**implicit grant** for its account. When a key's account has a primary DID and a
request is authorized against a scope, capability grants for that DID are
**unioned** with the key's own permissions — grants can only *add* capability, so
existing clients keep working exactly as before. See
[`docs-site/docs/guides/use-the-api.md`](../../docs-site/docs/guides/use-the-api.md).

## Spaces (admin claim)

A **space** is an identity (`kind=space`) that persons administer and publish on
behalf of. Claiming is **TOFU**: the first admin bind wins; the space key signs
the claim so it is offline-verifiable. Optional domain binding is available (see
below) and is additive — informal spaces without a domain still work.

```bash
ohm identity identities create --account-id <uuid> --kind space --name "MIT FabLab"
ohm identity spaces claim --space-did did:key:z… --admin-did did:key:z…
ohm identity spaces show did:key:z…
```

A claimed space admin may issue **space-scoped** grants
(`scope.kind=space`, `scope.target=<space_did>`); those are honored at resolution.

Facility **write admin** on this node is not the same as exclusive network
ownership of a makerspace. A deferred verification ladder is sketched in
[Facility claim ladder (stub)](facility-claim-ladder-adr.md).

## Attestations (certification / reputation)

An **attestation** is a signed, durable fact: *"issuer_did asserts `<type>` about
subject_did (optionally over content_hash)."* Unlike grants, attestations do not
expire by default and do not confer permission — they are reputation inputs.

- **`type`** is an open string with well-known constants (`authored`, `published`,
  `certified`, `vouch`, `space_member`, …). Unknown types are stored and federated
  but ignored by reputation helpers until understood.
- **R3 certification** binds firm DID → **bundle hash** → version. The bundle hash
  is a Merkle root over `{manifest_content_hash + sorted per-file checksums}` from
  a package pin record (`packaging.pin.bundle_hash`).
- Attestations live in their **own store** (out of the design content hash) and
  **ride the node-signed catalog record**. On ingest, peers verify each attestation
  signature (fail closed) and re-stamp into the local plane.

```bash
ohm identity attestations certify \
    --subject-did did:key:zFirm \
    --bundle-hash sha256:… \
    --version 1.2.0 \
    --manifest-content-hash sha256:…
ohm identity attestations list --subject-did did:key:zFirm
ohm identity reputation did:key:zFirm
```

`reputation` returns known-type, signature-valid attestations about a subject —
no numeric scoring yet.

## Optional bindings (domain / OAuth)

Bindings are an **online convenience layer** on top of `did:key`. They are never
required for offline authz. A verified binding is durable evidence (and issues a
`domain_bound` / `oauth_bound` attestation).

**Domain** — prove control of a host by publishing
`https://{domain}/.well-known/ohm-did.json` with the DID + a one-time challenge:

```bash
ohm identity bindings domain-start --subject-did did:key:z… --domain example.org
# host the printed JSON at /.well-known/ohm-did.json, then:
ohm identity bindings domain-verify --subject-did did:key:z… --domain example.org
```

**OAuth / OIDC** — the IdP redirect dance lives in the frontend; once claims are
accepted, record the binding:

```bash
ohm identity bindings oauth --subject-did did:key:z… \
    --provider github --external-subject ada-lovelace
ohm identity bindings list --subject-did did:key:z…
```

## Trust-on-follow directory

Peacetime registry posture is a **local directory** of known DIDs (with optional
verified bindings and base URLs) that operators use when deciding who to follow —
not a central CA. Verified domain/OAuth binds refresh the subject's directory row
automatically.

```bash
ohm identity directory publish --did did:key:z… --name "MIT FabLab" \
    --base-url http://fablab.example:8001
ohm identity directory list
```

## Trust roots today, and where this is going

Grant issuers this node trusts:

1. **Local node identity** — always.
2. **Self-asserted** (`issuer == subject`) — isolated edge genesis; local only.
3. **Claimed space admin** — for grants scoped to that space.
4. **Followed peer DID** — peer-as-issuer for its cluster.

```bash
# Isolated edge: self-issue write on the local node
ohm identity grants bootstrap-edge --subject-did did:key:z…
```

See `notes/federated-identity-adr.md` for the full roadmap.

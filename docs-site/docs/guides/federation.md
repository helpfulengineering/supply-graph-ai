---
title: Connect to other nodes
area: federation
surface: selfhost
---

# Connect to other nodes

Federation lets your node follow another OHM node and pull the designs it
chooses to share. It is how a node joins a network without a central registry.
This page is the how-to. For why it works the way it does, and what stays in
your hands, read [federation and sovereignty](../about/federation-and-sovereignty.md).

Federation is **off by default**. A fresh node talks to nobody.

## Turn it on

Set one environment variable and restart the API:

```bash
OHM_FEDERATION_ENABLED=true
```

With Docker Compose, put it in `.env`. Compose passes it through.

The installer is different. Its `docker run` fixes its own environment and does
not pass this variable, so on an installer-made node you have to recreate the
API container with `-e OHM_FEDERATION_ENABLED=true` added, reusing the same data
directory and the same encryption and key settings the installer chose. Treat
that as a deliberate step, not a toggle.

While it is off, every federation route answers `404` with `Federation is not
enabled`, and **Settings → Federation** says so.

These settings sit beside it. The defaults are fine for a first connection.

| Setting | Default | What it does |
|---|---|---|
| `OHM_FEDERATION_NODE_NAME` | `OHM Node` | The name peers see for your node |
| `OHM_FEDERATION_SYNC_INTERVAL_SEC` | `60` | How often followed peers are synced in the background. Never faster than every 5 seconds |
| `OHM_FEDERATION_MDNS_ENABLED` | `true` | Announce this node, and look for others, on the local network. A `shielded` [security mode](security-modes.md) turns it off whatever this says |
| `OHM_FEDERATION_MANUAL_PEERS` | empty | Comma-separated peer URLs to look up on every discovery, for nodes mDNS cannot reach |
| `OHM_FEDERATION_DATA_DIR` | `~/.ohm/federation` (`/app/storage/federation` in the images) | Where the node's federation identity and follow list live. [Back this up](upgrades-and-backups.md) |
| `OHM_FEDERATION_NODE_ROLE` | `peer` | Leave it. `peer` is the only complete role in the code; `edge`, `relay` and `registry` are placeholders, and an `edge` node hides its own federation API |

Your node gets an identity of its own the first time it starts with federation
on: a `did:key` and a signing key. That key is what peers verify your records
against. It is stored as a file in the federation data directory, so treat
that directory as a secret.

## Follow a peer

Open **Settings → Federation**. Reading it needs no sign-in, but its actions
change your node, so on a node that requires a key for writes, sign in first.
The panel shows your node's DID, its role, the security mode, whether mDNS is
on, how many peers you know and follow, and how many records your own catalogue
holds.

1. **Discover** looks for peers on the local network and looks up every URL in
   `OHM_FEDERATION_MANUAL_PEERS`. Each one appears with its DID.
2. **Follow** the peers you trust. Following is the allow-list: a record from
   a node you do not follow is refused. The one exception is a design on a
   [curated list](curated-lists.md) you subscribed to.
3. **Sync followed** pulls now. You do not have to: once a peer is followed, your
   node syncs with it on the interval above.

Each peer row also has its own **Sync**, and **Unfollow**.

On the command line:

```bash
ohm federation status                       # who this node is, and its health
ohm federation peers --discover             # find peers, then list them
ohm federation follow did:key:z6Mk...       # follow by DID
ohm federation sync --peer https://peer.example   # follow that URL's node, then sync it
ohm federation follow did:key:z6Mk... --unfollow
```

`sync --peer` is the shortcut when you know a URL but not a DID. It identifies
the node, follows it, and syncs it in one step.

!!! note "These commands need a key on most nodes"

    `follow`, `sync` and `peers --discover` change state, and a node that requires
    a key for writes refuses them without one. That is every installer-made node and
    any node whose `ENVIRONMENT` is not `development` or `test`. Set `OHM_API_KEY` to
    a node admin's key and the CLI sends it, or use the Settings panel.

## What a sync does

A sync compares what you have with what the peer shares, then fetches only what
is missing.

- Every record travels signed. Your node checks the peer's signature, checks the
  record's content hash, validates the design as an OKH manifest, and checks
  any provenance and attestations it carries. A record that fails is refused and
  reported, and the rest of the sync continues.
- A design you already hold is skipped. If a peer's design has the **same id**
  as one of yours but different content, yours is kept and theirs is skipped
  as an `id_conflict`.
- Each sync counts the records it pulled and skipped, and lists any errors by
  content hash.
- Syncing only adds records. It never deletes one.

Other things move on their own commands:

| Command | What it does |
|---|---|
| `ohm federation okw-sync` | Pull the peer's facility catalogue. It is separate, and redacted before it leaves the peer |
| `ohm federation package-fetch --peer URL --bundle-hash HASH` | Fetch a design package from a followed peer, and rebuild it locally unless you pass `--no-rebuild` |

If you want only a hand-picked set of designs from a node rather than everything
it shares, use a [curated list](curated-lists.md).

## What arrives, and who can see it

A design pulled from a peer is stored on your node shared the way its publisher
shares it: `followers` or `public`, which are listed alike for your members and
visitors. It is verified, and attributed to the publisher in its provenance record.
Look for it in **Designs**.

Your node owns the copy, not the publisher. It is owned by the node's **root
account**, the one the installer's admin key acts as. Changing its visibility,
editing it, and deleting it all require being its owner, so those need that key. An
account that has been granted admin through a role does not own it, and the check
refuses it.

Designs pulled before this changed are still stored private, with no owner, and
nobody can list or manage them. Pulling again does not replace them, because the
node already has that design.

Facilities pulled with `ohm federation okw-sync` are treated the same way: shared as
their publisher shares them, owned by the node's root account, and listed under
**Facilities**. A facility pulled by an earlier release is stored private, with no
owner, like the designs above. A catalogue entry whose visibility this node does not
recognise is refused rather than guessed at.

A copied facility is not updated when the original changes. Match results that rely on its
machines say how old their status is: see
[Machines from another node](find-who-can-build-it.md#machines-from-another-node).

## What leaves your node

Your node publishes a **catalogue** that followers read. A design is in it only
if its visibility is **followers** or **public**.

| Visibility | In your catalogue? |
|---|---|
| `private` | Never |
| `members` | No. Members-only records are not shareable |
| `followers` | Yes |
| `public` | Yes |

New records are `private`. A record from before visibility existed, with no
visibility set, counts as `followers`, which is why an upgraded node's older
designs are shared once federation is on. Check
[who can see your data](who-can-see-your-data.md) before you turn it on, and
look at your oldest records first.

Each entry in the catalogue carries a signature from your node's key and the
design's provenance. Facilities go out in their own, redacted catalogue.

Following is pull-only: your node never pushes a design to a peer. A sync does
tell the peer two things, because it has to know what you are missing. It sends
your node's DID and the **content hashes** of the records in your catalogue. It
sends no design content, and only shareable records are in that list. A peer
that wants to know what you hold can learn that much from the hashes.

## Stop

- **Unfollow** a peer from its row in the panel, or with
  `ohm federation follow DID --unfollow`. Syncing stops.
- Unfollowing does **not** remove anything already pulled. Delete a pulled design
  as you would any other, with the node's root admin key (see
  [What arrives, and who can see it](#what-arrives-and-who-can-see-it)).
- To stop federating altogether, unset `OHM_FEDERATION_ENABLED` and restart.
  The routes go back to `404` and the background sync stops. Your federation
  identity and follow list stay in the data directory, so turning it on again
  resumes where you left off.

## When it does not work

| You see | It means | Do this |
|---|---|---|
| `404` `Federation is not enabled` | The variable is unset or false | [Turn it on](#turn-it-on) and restart |
| `404` `Federation API is not exposed for this node role` | `OHM_FEDERATION_NODE_ROLE` hides it | Set it back to `peer` |
| `403` `This node role does not accept inbound sync` | The peer's role refuses sync | Follow a node whose role is `peer` |
| `peer ... is not followed` | You synced a peer you have not followed | Follow it first |
| `digest exchange failed: ...` | The peer is unreachable, or its TLS or URL is wrong | Open the URL from the same machine; fix the address |
| `429` `Federation rate limit exceeded for ...` | A node is syncing too often | Wait and let the background interval do the work |
| A sync pulls zero and no error | The peer shares nothing yet. Records that are `private` are never in a catalogue | Ask the peer's operator what is `followers` or `public` |
| `401` from `ohm federation follow` | The node requires a key for writes and the CLI sent none | Use the Settings panel, or the API with a key |

More general symptoms are on [Troubleshooting](troubleshooting.md).

---
title: Curated lists
area: federation
surface: web
---

# Curated lists

[Following a node](federation.md) pulls everything it chooses to share. A
curated list is narrower: **a named set of pinned designs**. You subscribe to
the list, and your node pulls those designs and nothing else from that node.

Each pin names one exact version of a design, by its content hash. If the
author edits the design afterwards, the list does not move. The publisher
changes the pin on purpose, and the people who subscribed see that happen.

Lists live at **Lists** in the menu (`/lists`, or `g` then `l`).

!!! note "Federation has to be on"

    Lists are part of the federation API. On a node where
    [federation is off](federation.md#turn-it-on), the page can't load them and
    the routes answer `404`.

## Read lists

Anyone who can reach a node's federation API can read its lists, with no
sign-in. **Lists** shows the lists published on this node, each with a sequence
number. Open one to see who signed it and every design it pins, one hash per
line.

That is also how you find a list on someone else's node. There is no
network-wide directory. Ask the publisher for their node's address and the
list's id, or read the node's own list at
`https://their-node.example/v1/api/federation/lists`.

!!! warning "A list is public to whoever can reach the node"

    The name and the pins of a list are not secret, because a subscriber has to
    be able to fetch them. Do not put anything in a list's name that you would
    not put on a poster.

## Publish a list

**Who may.** A **node admin** publishes a list for the node, signed by the
node's own key. An **organisation's admin** can publish one for that
organisation. Another member gets `403`, and the page says why. The
[roles page](roles-and-permissions.md) has the full picture.

**What you can pin.** Only designs that are already shareable: visibility
`followers` or `public`. A design that is `private` or `members`-only is
refused with `400` and `Design <hash> is not shareable`, so a list can never
widen who sees a record. If you meant to share it,
[change its visibility](who-can-see-your-data.md) first. A design from before
visibility existed counts as `followers`, so it is allowed.

**Finding a design's hash.** Your node's catalogue lists exactly the designs
you may pin, with the hash of each:

```bash
curl https://your-node.example/v1/api/federation/catalog
```

Each entry carries `title`, `version` and `content_hash`. The hash changes
whenever the design's content does. That is why a pin is exact.

**Publishing.** On **Lists**, under **Publish a list**:

| Field | What to enter |
|---|---|
| **Name** | What subscribers will see |
| **Pins** | One content hash per line |
| **Organisation** | The organisation's DID, to publish for it. Leave it empty to publish as this node |

Or from the command line:

```bash
ohm federation lists publish --name "Field designs" \
    --pin sha256:3f1c... --pin sha256:9ab2...
```

`--publisher DID` publishes for an organisation. Set `OHM_API_KEY` to a key that
may do it, because these commands send it.

A new list starts at sequence 1.

## Change a list

Open the list and use **Publish the next version**. It starts with the current
name and pins. Edit them and choose **Publish this version**. The sequence goes
up by one, and the list is signed again.

To replace a design with a newer version, write the new hash, then
`replaces`, then the old one:

```text
sha256:new... replaces sha256:old...
```

or on the command line:

```bash
ohm federation lists update LIST_ID --name "Field designs" \
    --pin sha256:new... --replaces sha256:new...=sha256:old...
```

Subscribers keep both versions and the old one is labelled as replaced. Without
`replaces`, dropping a hash is a removal, and the label says so.

Only the publisher can edit a list. Anyone else gets `403`, "Only that list's
publisher can edit it". A `replaces` that names a hash the list doesn't
currently pin gets `400`, "is not a pin this edit removes".

## Subscribe to a list

Subscribing is an admin action. On **Lists**, enter the **Peer** (the node's
URL) and the **List** (its id), then choose **Subscribe**. Or:

```bash
ohm federation lists subscribe --peer https://peer.example --list field-designs
```

Your node fetches the list, checks its signature, and from then on includes its
designs in every sync. You do not need to follow the peer for this. A list is the
one exception to the follow rule.

| The publisher... | You get |
|---|---|
| Adds a pin | The design, on the next sync |
| Replaces a pin | Both versions. The old one is labelled superseded, with the hash that replaced it |
| Removes a pin | You keep the design, labelled removed from the list |

Nothing already stored is deleted because a list changed. To read the labels:

```bash
ohm federation lists marks
```

Your subscriptions are listed on the same page, each with an **Unsubscribe**
button. The command is `ohm federation lists unsubscribe`. Unsubscribing stops
the pull and leaves the designs you already have.

!!! warning "What arrives is stored private, with no owner"

    Designs pulled through a list are stored the same way as designs pulled by
    following a node. That limit is explained in
    [Connect to other nodes](federation.md#what-arrives-and-who-can-see-it).

## For organisations

An organisation's lists let a collective say "these are the designs we stand
behind". The Organisation field takes the organisation's DID, and this node must
hold that organisation's key. You'll get `403` with "Only that organisation's
admin can publish its list." if you are not its admin, or "No signing key held
for that organisation." if this node doesn't hold the key. See
[Publish for an organisation](publish-for-an-organisation.md).

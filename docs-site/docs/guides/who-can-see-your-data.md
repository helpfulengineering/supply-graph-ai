---
title: Who can see your data
area: identity
surface: web
---

# Who can see your data

If you're putting a workshop's address into someone's software, you're entitled
to know exactly what happens to it. This page is that answer.

Three controls do the work. **Visibility** decides *whether* a record leaves this
instance and to whom. **Inventory visibility** decides who sees a facility's
machines. A **disclosure profile** decides *how much* of a facility peer instances
receive.

## Visibility: whether, and to whom

Every record has one of four settings.

| Setting | What happens |
|---|---|
| **Private** | The record stays on this instance. Nothing is exported to anyone. |
| **Members** | Anyone signed in to this instance can see it. It is never exported, and anonymous visitors don't see it. |
| **Followers** | Shared with peer instances that this one has chosen to connect to. |
| **Public** | Available to anyone who asks this instance for its catalogue. |

**New records are private.** Nothing is shared because you created it — sharing
is a decision you make afterwards.

Each design and facility in the lists, search results and map carries a badge
with its setting, so a record you have not shared yet is visible at a glance.
Maps of Making entries have none: they come from a public directory, not from
this instance.

**Members** suits a volunteer sharing a home printer with the organisation that
runs the instance. It is only as narrow as who can join. On an `open` node,
anyone who registers becomes a member. An `invite` or `closed` node keeps
membership to the people an operator let in. See
[Join a node](join-a-node.md).

Visibility governs **both** ways a record can leave: the federation catalogue
that peer instances read, and this instance's own API. A private record is
returned only to the account that created it. For anyone else, signed in or
not, it is not listed, not searchable, and fetching its id directly answers
"not found" rather than confirming it exists. Visibility decides who *else* can
see a record, never whether you can.

To see everything you have created, shared or not, ask for your own records
only:

```bash
ohm okh list-manifests --mine
ohm okw list-facilities --mine
```

Over the API, add `mine=true` to `GET /api/okh`, `GET /api/okw` or
`GET /api/okw/search`.

In the web interface, your account page lists every design and facility you
created, with its visibility. Tick the ones to change, pick a level, and the
page says who will receive them before you apply. Each record then shows
whether it changed.

To change several records at once from the command line, give
`visibility set` more than one id:

```bash
ohm okh visibility set <id> <id> <id> members
```

Each id reports one of three results: `changed`; `not_yours`, if someone else
created it; or `not_found`, if it doesn't exist or you can't see it. The
records you own are changed even when others in the same request are refused.
Over the API, `POST /api/okh/visibility` and `POST /api/okw/visibility` take
`{"ids": [...], "visibility": "members"}`, with at most 500 ids per request.

Choosing a new setting on a design or facility doesn't apply it straight away.
The page first says who will receive the record at that setting, and the change
happens only when you confirm it.

## Your machines: a setting of their own

A list of machines tells a thief what is worth taking, so it has its own setting,
with the same four levels: private, members, followers and public.

**Machines start at members**, even when the facility is public. Anyone signed in
to this instance sees them; anonymous visitors and peer instances don't. The
machines are never shown more widely than the facility itself. On an instance
where anyone can register, "members" is no barrier, so choose private there if
the list matters.

To change it, open your facility, find **Sharing**, and choose a level under **Machine
inventory visible to**. Only the account that created the facility can.

This replaces the **Equipment** tick in the disclosure profile. If you had ticked it for
your facility's current audience, that choice stands until you set a level here.

```bash
ohm okw inventory-visibility show <facility-id>
ohm okw inventory-visibility set <facility-id> public
```

Over the API, use `GET` and `PUT /api/okw/{id}/inventory-visibility`.

**Some details are only ever yours.** A machine's serial number, owner, location
and notes, and any extra fields OHM doesn't recognise, are returned to the account
that created the facility and to no one else, at every level. The one exception is
an administrator opening a private record under break-glass access, which is
recorded where you can see it.

**Hidden machines still match.** A design that needs a laser cutter can find your
facility while your machine list stays hidden. The result names your facility and
the process, and marks the machine list as hidden. It does not name the machine
or give its size.

That has a limit you should know about. Someone patient enough can **guess a hidden
machine's size** by matching designs of different sizes and seeing which ones your
facility can make. The processes your facility offers are also visible to anyone
who can see the facility. If either is a problem, make the facility itself
private.

## Disclosure profiles: how much

This is the part that matters most, and the part most systems get wrong. Being
findable and being exposed are different things, and OHM treats them separately.

A record is split into groups, and you choose which travel, per audience:

| Group | Contains |
|---|---|
| **Identity** | Name and status — **always included** |
| **Location** | Address, access details, loading dock |
| **Operations** | Hours, contact, capacity |
| **Supply** | Materials and products |

You set these separately for **followers** and for **public**. So a workshop can
be publicly discoverable — visible on the map, matchable by capability, showing
its processes — while its **address is shared only with peers you
trust**, or with nobody.

The default is deliberately conservative: identity only, unless you say
otherwise.

**Scope, stated plainly:** disclosure profiles currently shape what goes to
**peer instances** over federation. They do not yet redact what this instance's
own public API returns for a shareable record — there, visibility decides
whether the record is served, and everything but the machines is served whole. Two
consequences worth knowing before you publish an address: marking a record
`followers` or `public` on an instance with a public API means its address is
readable from that API, and `location` is presently one group, so a profile
cannot yet keep coordinates while withholding the street.

## Seeing what others see

The sharing panel shows a **preview of what a given audience will actually
receive**, built from your current settings. Use it before publishing, rather
than reasoning about what should happen.

Where visibility is private, the preview says so plainly: nothing is exported.

## Saved solutions

Running a match can save its supply tree, and those saved solutions are listed
back to you at **Solutions** in the menu. That listing is scoped to the account
your API key belongs to: it returns your own solutions and no one else's, and
it returns nothing at all to a caller with no key. Solutions saved before this
scoping existed carry no owner and are listed for nobody.

The supply tree itself is reachable by its own address, and that address is not
account-scoped. The id is a long random UUID, so holding the link is the
permission — which is what makes a supply tree shareable with a collaborator or
a facility without either of you needing an account here. Treat the link the
way you'd treat any unlisted URL: anyone you send it to can open it, and so can
anyone they send it to.

## What is counted when you sign in

This instance counts how many times a day someone opened the sign-up, sign-in or
recovery form, how many attempts worked, and why the others did not. Its admins and
coordinators see those totals, so they notice when people cannot get in.

It is only a number for each day. The counts hold no username, network address,
browser details or time of day, and nothing connects one attempt to another. A
link from an admin counts as a sign-up, or as a recovery if it resets a password.
The totals are shown for 30 days, deleted the next time anyone uses one of the forms after that,
and never sent to other instances.

The instance's log is separate. It has a line for each attempt, without the username
you typed. Unless the instance is `shielded`, the log also has the network address
each request came from.

## When an admin gives you a link

An admin can let you back in with a
[reset link](join-a-node.md#lost-your-recovery-code). Whoever uses that link gets into
your account, so an admin could use one to act as you and see your private records. It
cannot happen without a trace: your password stops working, and **Account** shows when a
link was used and which admin made it.

## What this doesn't cover

**Anyone who has already received a record has it.** Federation is
copy-based — if a peer synced your record while it was public, tightening the
setting later stops future sharing but doesn't reach back. This is true of
anything published anywhere; it's worth being conscious of before publishing an
address, not after.

**Other instances make their own choices.** This instance honours your settings.
An instance run by someone else holds their own copy under their own operator's
control. That's the trade federation makes: no central authority means no central
enforcement either. It's why *who you choose to federate with* is a real
decision — see [federation and sovereignty](../about/federation-and-sovereignty.md).

**Records you didn't create.** If a workshop's details came from a directory
where the space published them itself, that publication is theirs and continues
regardless of anything set here.

## If you need more control than this

Run your own instance. Then the records never leave your infrastructure at all
unless you export them, and jurisdiction is whatever you decide it is. See
[run your own node](run-your-own-node.md).

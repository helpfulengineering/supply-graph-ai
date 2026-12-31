---
title: Roles and permissions
area: identity
surface: web
---

# Roles and permissions

"Why can't I?" is the most common question about a node, and the answer is
spread across several pages. This page is the one place that lists who can do
what, and what each refusal means.

Two things decide whether you can do something: **what your credential carries**
(its permissions), and **whose record it is** (ownership). Both are checked on
every request.

## The five roles

| Role | How you become one | What sets it apart |
|---|---|---|
| **Visitor** | You do nothing: no account, no key | Reads what is shared. Writes only where the node doesn't require a key |
| **Member** | [Register](join-a-node.md), or use an invite | `read` and `write`. Can add records and mint your own keys. **Never `admin`** |
| **Coordinator** | A node admin grants you `coordinate` | A member who can mint invites and see who is on the node |
| **Organisation admin** | A node admin [claims an organisation](publish-for-an-organisation.md) with you as its admin | A member who can affiliate people with that organisation and publish its curated lists |
| **Node admin** | An admin [makes your account an admin](manage-people.md#make-someone-an-admin), or you hold a key with `admin` | Configures the node, after entering their password again. Does **not** see other people's private records |

A **script** an admin [adds](get-a-write-key.md#add-a-script) is not a person and has none of
these roles. It reads what a member can, writes only if it was added with write access, and
changes only the records it made.

A grant cannot make anyone an admin. Any made before 0.20.0 [no longer
work](manage-people.md#people-who-were-admins-through-a-grant).

Registering never makes you an admin. Self-service registration, recovery and
minting a second key all stop at `read` and `write`, so a node cannot hand out
operator rights to anyone who can reach it.

An admin passes every permission check, including `coordinate`. A coordinator
does not pass the admin ones.

## What each role can do

**Yes** means allowed. **Own** means only on records you created.

### Records

| You want to | Visitor | Member | Coordinator | Node admin |
|---|---|---|---|---|
| Browse designs and facilities that are shared | Yes | Yes | Yes | Yes |
| See records marked `members` | No | Yes | Yes | Yes |
| See your own `private` records | n/a | Own | Own | Own |
| See someone else's `private` record | No | No | No | No |
| Add a design or facility | Only if the node doesn't require a key | Yes | Yes | Yes |
| Change visibility, edit, or delete a record | No | Own | Own | Own |
| Run a match | Yes | Yes | Yes | Yes |
| Match by uploading a file | Only if the node doesn't require a key | Yes | Yes | Yes |
| Generate a design from a URL | Yes | Yes | Yes | Yes |
| Have the language model help with it | Only if the node is open to everyone | Yes, unless it is off | Yes, unless it is off | Yes, unless it is off |
| Make quote documents | Yes | Yes | Yes | Yes |
| Download a quote bundle | Needs a write key, unless the node opens it | Yes | Yes | Yes |

An admin gets **no extra view of records**. A list shows an admin exactly what
it shows any signed-in member. An admin can list the ids of everything on the
node through the inventory surface, but cannot open a private record, edit
someone else's, or delete it. That is deliberate.

The one exception is `crisis` mode, which switches on a break-glass route that
lets an admin read a single private design by id. In every other mode it is
refused. See [security modes](security-modes.md).

A record with **no owner** can be edited or deleted by nobody, an admin
included. Designs pulled from a peer by older versions are stored this way; newer
ones are owned by the node's root account. See
[connect to other nodes](federation.md#what-arrives-and-who-can-see-it).

### People and keys

| You want to | Visitor | Member | Coordinator | Org admin | Node admin |
|---|---|---|---|---|---|
| Register, sign in, recover | Yes | n/a | n/a | n/a | n/a |
| See who you are (`whoami`) | No, needs a credential | Yes | Yes | Yes | Yes |
| Mint, list, revoke your own keys | No | Yes | Yes | Yes | Yes |
| Mint invites, see the member list | No | No | Yes | No | Yes |
| Set who may register | No | No | No | No | Yes |
| Grant `coordinate` | No | No | No | No | Yes |
| Make someone an admin, or stop them being one | No | No | No | No | Yes, with a password entered in the last 5 minutes |
| Add a person, or give a locked-out member a reset link | No | No | No | No | Yes, with a password entered in the last 5 minutes |
| Add a script, replace its key, or disable it | No | No | No | No | Yes |
| Affiliate people with an organisation | No | No | No | Yes, for its own | No, unless they are that organisation's admin |
| Create or claim an organisation, issue grants | No | No | No | No | Yes |

A key a member mints can carry `read` and `write` only. See
[manage people](manage-people.md) and [get a write key](get-a-write-key.md).

### Running the node

| You want to | Who |
|---|---|
| Configure storage, or the LLM provider and its key | Node admin. Never relaxed, even in development |
| Choose [who can use the language model](configure-an-llm.md#who-can-use-the-language-model) | Node admin. Never relaxed, even in development |
| Publish a curated list for the node | Node admin |
| Publish a curated list for an organisation | That organisation's admin |
| Subscribe to a curated list | Node admin |
| Follow, unfollow or sync a peer | **Any key with `write`.** This is not admin-only |
| Read the public security policy | Everyone |

Following a peer changes what lands on the node and what the node asks others
for, and a write key is enough to do it. If that is too loose for your node, keep
write keys to people you trust, or leave [federation](federation.md) off.

## When writes need a key

Whether an anonymous caller may write at all depends on the node.

- **`ENVIRONMENT=development` or `test`, in `peacetime` mode.** Writes are open.
  A record created with no key belongs to a local development identity, so you
  can read it back.
- **Anything else** (that includes an unset or unrecognised `ENVIRONMENT`). A
  write needs a key with `write`.
- **`crisis` and `shielded` modes** always require a key for writes.

The installer sets `ENVIRONMENT=production`. **Docker Compose does not**: it
defaults to `development` unless your `.env` says otherwise, which leaves writes
open to anyone who can reach the node. See
[Run your own node](run-your-own-node.md#before-anyone-else-can-reach-it) and
[security modes](security-modes.md), which describes the same switch.

When writes are open, the `admin` checks that guard those writes open with them.
The ones the table calls "never relaxed" stay closed: storage, the LLM provider
and who may use it, who may register, granting `coordinate`, and choosing who is an
admin.

## What a refusal means

| You see | It means | What to do |
|---|---|---|
| **401** "Not signed in", or `Missing authentication token` | The request carried no valid credential | Sign in, or send your key as `Authorization: Bearer ...` |
| **401** `Invalid authentication token` | No stored key matches. The secret is wrong, or you sent a key id or the `Token (store now, shown once):` label along with it. A session cookie can't be used as a Bearer token | Paste only the secret, or mint a new key |
| **401** `API key has been revoked` | An admin, or you, revoked this key | Mint a new key |
| **401** `API key has expired` | Self-service keys expire | Sign in again, or recover your account |
| **401** `That account is disabled` | An admin disabled the account. Its keys and sessions stop working | Ask your node's operator |
| **401** `Invalid authentication token format. Expected 'Bearer <token>'` or `Empty authentication token` | What arrived was not shaped like a key | Send `Authorization: Bearer <key>` with the key itself |
| **401** `LLM-enabled generation requires authentication` | The node keeps its language model for people with an account | Sign in, or generate without it (`no_llm=true`) |
| **401** `This node's LLM runs for signed-out visitors are used up for today` | The node is open to everyone, up to a daily limit that visitors share | Sign in, generate without it, or wait until midnight UTC |
| **403** "Not allowed", `This operation requires the 'write' permission` | You are signed in, and the key lacks the permission | Ask an admin, or use a key that has it |
| **403** `This operation requires the 'admin' permission` | The action is for node admins | Ask your node's operator |
| **403** `Enter your password to use admin access.` (`admin_password_needed`) | You are an admin, and your admin access is locked in this browser. It locks after 30 minutes without admin work | Enter your password. The web app asks for it, then sends the same request |
| **403** `This operation requires the 'coordinate' permission` | The action is for coordinators and admins | Ask an admin to grant it |
| **403** `You do not have write access to this manifest` (or `facility`) | The record is not yours, or has no owner | Ask its owner. Admins cannot override this |
| **404** "Not found" on a record you know exists | It is private and not yours. A hidden record answers `404`, not `403`, so asking does not confirm it exists | Ask the owner to change its visibility |
| **403** `This request failed the CSRF check.` or `This request's origin is not allowed.` | A cookie-signed request from a page the node does not trust | Use the node's own web app, or an API key |

Refusals while signing up, signing in or recovering an account carry a fixed
`reason` as well as a message. They are listed in
[Troubleshooting](troubleshooting.md#someone-cant-sign-up-sign-in-or-recover).

A stale key on a **read** does not give a `401`. The request is treated as
anonymous and you simply see less. If a list looks shorter than it should, check
you are still signed in.

## Check what you hold

In the web app, open **Account**. From a terminal:

```bash
OHM_API_KEY=... ohm identity whoami
```

It shows your account, whether it is an admin (`admin_role`), your key's permissions, and any capabilities the node has
granted you, such as `coordinate`. The two are listed separately, because
`coordinate` is a grant on this node and not part of the key.

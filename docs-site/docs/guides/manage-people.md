---
title: Manage people on a node
area: identity
surface: web
---

# Manage people on a node

**People** is where this node decides who may join, who is already here, and
who may act for an organisation. It is not Settings: Settings is storage,
language-model credentials, and identity machinery. Your own keys and sessions
stay under **Account**.

| Drawer | For |
|---|---|
| **People → Invites** | Mint and revoke registration links |
| **People → Members** | See who is on the node and their facilities |
| **People → Organisations** | Affiliate people so they can publish for an org — [Publish for an organisation](publish-for-an-organisation.md) |

An **admin** sees all three. A **coordinator** sees Invites and Members. A
member who administers an organisation sees Organisations. Everyone else uses
Account.

## Who may join

Self-service registration is a setting you store. It overrides the security
mode. Unset, `peacetime` and `crisis` are open and `shielded` is closed. You
can open registration on a shielded node, or close it on a peacetime one.

```bash
ohm identity registration --set invite
```

`open`, `invite`, or `closed`. This needs an admin key.

| Setting | What happens at `/register` |
|---|---|
| `open` | Anyone can create an account. No link required. |
| `invite` | Signup only with a valid invite link. |
| `closed` | Every signup is refused, including one that carries an invite. |

To admit particular people, use `invite`, or [add them yourself](#add-a-person).
`closed` means nobody can join on their own, and an invite does not get around it.
A person you add still can.

People who find sign-ups closed, or need an invite, are told to contact the name
in `OHM_NODE_OPERATOR`. Set it to something they can act on, such as
`Mitra (mitra@example.org)`. Unset, it says only `the operator of this node`.

### Mint an invite

When the setting is `invite`, mint a link from **People → Invites**, or:

```bash
ohm identity invite mint --ttl-days 14
ohm identity invite mint --ttl-days 14 --use-limit 20
ohm identity invite list
ohm identity invite revoke INVITE_ID
```

Mint prints `/register?invite=...` once. Share that URL. The link works until
it expires, you revoke it, or it reaches the use limit you set. Multi-use is
the default until you set a limit.

The page a person opens names this node and who runs it
(`OHM_FEDERATION_NODE_NAME`, `OHM_NODE_OPERATOR`). What they see after that is
[Join a node](join-a-node.md).

Only an admin changes who may register. A coordinator mints and revokes
invites; they cannot flip `open` / `invite` / `closed`.

## Add a person

Use this when you know who you want on the node. It works whatever **who may join**
is set to, `closed` included. Only an admin can do it.

1. Open **Settings → Keys & accounts**.
2. Under **Accounts**, enter the person's display name and choose **Add a person**.
3. Copy the link and send it only to them, by a way you trust. It is shown once.

They open it, choose a username and password, and are signed in. Until then the
account is marked **Cannot sign in yet**. The link works for 7 days. If it runs out
or gets lost, choose **Create setup link** beside their name: the new link replaces
the old one.

```bash
ohm identity setup-link create --name "Grace Hopper"
ohm identity setup-link create --account-id ACCOUNT_ID --ttl-days 14
ohm identity setup-link list
ohm identity setup-link revoke ACCOUNT_ID
```

**Cancel link**, or `revoke`, stops a link before it is used. The account stays. In the
browser, creating a link needs your password entered in the last 5 minutes. OHM asks if
it was longer ago.

An invite is better for a group: one link lets many people join, and a coordinator can
make it.

## Someone is locked out

A member who has their recovery code does not need you:
[they use it themselves](join-a-node.md#forgot-your-password). For one who has lost both
the password and the code:

1. **Make sure it is really them**, by a way you already know, such as a call. Whoever
   has the link gets the account and its private records.
2. Under **Settings → Keys & accounts**, choose **Create reset link** beside their name,
   or use `ohm identity setup-link create --account-id ACCOUNT_ID`.
3. Send it only to them. It works once, for 1 day.

They choose a new password and keep their account and records. Nothing changes until they
use the link. When they do, every browser is signed out, every key on the account stops
working, and they get a new recovery code. Their account page shows when it was used and which admin
made it, and the node logs that too.

## Coordinator reach

A coordinator helps run membership without holding the admin key. Grant it
from **Settings → Grants** (Identity group), or:

```bash
ohm identity coordinate did:key:z...
```

The grant lasts **180 days in every** security mode. The command and the
Grants panel both show the expiry.

### What they get

**People → Invites** and **People → Members**.

Members lists each account's display name and username, and each member's
facilities: the name, the processes, and the visibility. The street address
and the rest of the facility record stay out — that is deliberate.

### What they do not get

A coordinator does not get storage, language-model credentials, the security
mode, or **who may register**. A coordinator **does not read a private
record**, and their list of designs is the same as any other member's.
Affiliating someone to an organisation stays with that organisation's admin —
see [Publish for an organisation](publish-for-an-organisation.md).

`members` visibility (signed-in accounts on this node) is only as private as
your registration setting. On an open node, treat it accordingly; invite or
closed registration is the usual pairing. Details:
[Who can see your data](who-can-see-your-data.md).

## Is anyone failing to join?

**People → Members** starts with **Joining and signing in**: how many people tried
to sign up, sign in or recover an account, how many got through, and what stopped
the rest. Admins and coordinators see it, or:

```bash
ohm identity signup-stats
```

The first sentence covers the last 7 days. **Days to look into** lists the days when
people tried to join and nobody could, or when the node itself broke. **Every day**
has the last 30. Days are in UTC.

| What you see | What it means | What to do |
|---|---|---|
| Many **opened**, few attempts | People looked at the form and left, or the form told them what to change before sending. Those are not counted as attempts. If sign-ups are closed or need an invite, they were told so instead. | Open `/register` yourself in a private window. |
| **invite expired**, **revoked** or **used up** | A link you shared no longer works | [Mint a new one](#mint-an-invite) and share it where the old one was. |
| **setup or reset link** expired, already used or cancelled | A link you sent one person no longer works | [Create a new one](#add-a-person) for them. |
| **setup or reset link not recognised** | The link was cut short, a newer one replaced it, or it is for another node | Send the newest one again, whole. |
| **invite not recognised** | The link was cut short, or is for another node | Send it again, whole. |
| **no invite**, **sign-ups closed** | They tried without a way in | [Check who may join](#who-may-join). |
| **username taken**, **username not allowed**, or a password reason | The page told them, and they can choose again | Nothing, unless nobody got through that day. |
| **wrong username or password**, **recovery code not valid** | Mostly typing mistakes | Nothing for a few. Many in one day can be someone guessing passwords. |
| **fault on this node** | The node broke. Nothing the person did | Look now: [Troubleshooting](troubleshooting.md#start-with-three-checks). |

[Troubleshooting](troubleshooting.md) lists every reason, and how to find the log
line for one attempt.

The numbers are attempts, not people: someone who tries three times counts three
times. They cannot tell you who it was. What is counted and what is not is in
[Who can see your data](who-can-see-your-data.md#what-is-counted-when-you-sign-in).

## Make someone an admin

An admin is a member with a role. They sign in as themselves and enter their password
to change the node, so nobody has to share the admin key.

Open **People → Members** and choose **Make admin** beside their name. **Remove admin**
is in the same place, and takes effect on their next request. Only admins see these
buttons. From a terminal, with an admin key:

```bash
ohm identity accounts list
ohm identity accounts make-admin ACCOUNT_ID
ohm identity accounts remove-admin ACCOUNT_ID
```

- Making or removing an admin in the browser needs your password entered in the last 5
  minutes. OHM asks if it was longer ago.
- Only a person with a username and password can be an admin.
- Removing the role also turns off any admin keys on that account. The account, its other
  keys and its records stay.
- The only admin cannot be removed. The admin key the node was set up with counts as one,
  unless the node ignores it (`AUTH_MODE=storage`).

On a new node nobody has the role yet. The installer's setup link makes you the
[first admin](run-your-own-node.md#the-first-admin). On a node that is already in use,
sign in with your ordinary account, then make it an admin once with the
[admin key](signing-in-accounts-and-keys.md#the-admin-key).

### People who were admins through a grant

Before 0.20.0 a grant could give someone admin access. Grants no longer do, because
that access never asked for a password. After the upgrade, those people keep their
account and everything else they had, and lose only the admin part.

If there are any, **People → Members** names them to admins under **No longer admins**. Nobody is made an admin for you: choose **Make admin** beside each person who
should still be one. They drop off the list when you do, when the old grant expires, or
when you revoke it. Revoke it if they should not be an admin and you might
[go back to 0.19](upgrades-and-backups.md#from-0200-to-0192), where it would work again. `ohm identity accounts list` marks them `admin grant no longer works`, and
the node logs their account IDs each time it starts.

A script that relied on such a grant needs an admin key instead.

What admins see when they sign in is in
[Signing in, accounts and keys](signing-in-accounts-and-keys.md#if-you-are-an-admin).

## Disable an account

```bash
ohm identity accounts list
ohm identity accounts disable ACCOUNT_ID
```

This needs an admin key. `accounts list` shows the account ID, which is not the same as
a key ID. From the next request on, the person cannot sign in, and their API keys and
browser sessions are refused. No new key can be created for the account. Their records
stay on the node.

There is no command to enable an account again. OHM refuses to disable the root account,
or the only account with admin access.

## Accounts left over from failed sign-ups

Before 0.19.0, each sign-up refused because the username was taken left an empty
account behind. They do no harm: nobody can sign in to one or act as it. To see them:

```bash
ohm identity accounts list --unused
```

This lists accounts with no username, recovery code, key or identity. An account an
admin made and has not used yet looks exactly the same, so OHM deletes none of them.
One with a setup link that still works is left out of the list.
Disable any you do not recognise.

## Where this sits next to Settings

| Task | Where |
|---|---|
| Make someone an admin | **People → Members** |
| Add a person, or let one back in | Settings → Keys & accounts |
| [Add a script](get-a-write-key.md#add-a-script), or replace its key | Settings → Keys & accounts |
| Create an organisation | Settings → Spaces |
| Paste an admin key / session | Settings → Session (Access) |
| Grant coordinate | Settings → Grants (Identity) |
| Mint invites, see members | **People** |
| Storage, LLM, federation | Settings → Node |
| Your own keys and recovery | Account |

Installing the node itself is still [Run your own node](run-your-own-node.md).
This page is the membership work after it is up.

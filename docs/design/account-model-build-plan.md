# Account model: build plan

Status: **approved 2026-12-30.** It builds the decisions from step 3 of the
[sign-up and sign-in plan](sign-up-and-sign-in-plan.md#decided), plus four that came up while
reading the code. Those are under [Also decided](#also-decided).

Target release: **0.20.0**.

## What changes for people

| Who | Today | After |
|---|---|---|
| Someone setting up a node | Pastes a long key into **Settings → Session** | Opens a one-time link and chooses a username and password |
| An admin, day to day | Pastes the shared admin key again in every new tab | Signs in as usual, and re-enters their password for admin work |
| A member who lost both password and recovery code | Is locked out for good | Gets a one-time reset link from an admin |
| An admin adding a person | Creates an account nobody can sign in to | Sends a one-time setup link |
| Someone running a script | Uses a key that belongs to a shared account | Uses a service account with its own name and an expiring key |

The master key (`API_KEYS`), admin keys and existing API calls keep working.

## How it will work

### The admin role

- The role is an object of its own, `auth/admins/{account_id}.json`, holding who granted it
  and when. It is **not** a field on the account. Sign-in and recovery read an account,
  change it and save all of it, so one that started before a demotion could write the role
  back. Revoked keys had this bug and were fixed the same way.
- The role alone gives nothing. An admin's session has `read` and `write`, like any
  member's, until they re-enter their password.
- Unlocking marks **that session** on the server, never the cookie. While it is unlocked and
  the role still exists, the session also carries `admin`. The routes that check for
  `admin` then need no change.
- It locks after 30 minutes without an admin request, 4 hours after unlocking, on sign-out,
  or at once when the role is removed or the account disabled.
- Making or removing an admin, and creating a setup or reset link, need the password entered
  in the last 5 minutes. Requests made with an admin key are exempt: they have no password.
- `whoami` says whether the caller is an admin and whether they are unlocked. The web app
  needs both, or it would treat a locked admin as an ordinary member and hide Settings.

**Is this safer than today?** Yes. Admin stayed out of sessions so that a script injected
into a page could not reach admin routes. In practice admins paste the admin key into the
page instead, where such a script could copy it and use it from anywhere, for good. An
unlocked session can be misused only from that browser, and only until it locks.

### Setup and reset links

- One mechanism with two uses. An account that cannot sign in yet gets a **setup** link. One
  that can gets a **reset** link.
- The link holds 32 random bytes. The node stores only a digest. It works once, expires, and
  can be revoked. Making a new link for an account cancels the last one.
- The secret goes after a `#` (`/setup#...`), so browsers never send it to a server and it
  cannot appear in a request log.
- Creating a reset link changes nothing on the account. Using it sets the new password, ends
  every session and key on the account, and issues a new recovery code.
- Links work on a `closed` node, which is how an admin lets a particular person in.

### Scripts

- A script is an account of a new kind, `service`. It has no password and cannot sign in to
  the website, be an admin, coordinate, or count as a member.
- It reads what any signed-in member can read, including members-only records. It can change
  only its own records.
- Replacing its key keeps the account, so its records stay its own.

## Slices

One pull request each, in order, into `main`. The rules are the same as last time: the
failing test first; service, API, CLI, web and docs in the same slice; done when
`make ready` and `npm run frontend-ready` pass.

### 1. Passwords

- Check new passwords against a list of common ones that ships with OHM. Keep only entries of
  10 characters or more, since shorter ones are already refused. Record where the list came
  from and its licence.
- One function decides, given whether the password is for an admin (15 characters) or a
  member (10). New reason: `password_common`.
- **Change password** on the account page, with `POST /api/identity/password` and
  `ohm identity password`. There is no way to do this today short of using up a recovery
  code. It asks for the current password and signs out other browsers. API keys keep working.
- Existing passwords are never checked at sign-in.

**Done when** every form that sets a password refuses a common one and says why, and a member
can change theirs while signed in.

### 2. The admin role

- Grant and remove the role: API, `ohm identity accounts make-admin` and `remove-admin`, and
  buttons under **People → Members** that only admins see.
- Unlock and lock endpoints. A wrong password there answers `403`, not `401`: the web app
  takes a `401` to mean the session has ended and would sign the admin out. Wrong attempts
  count towards the same slowdown as sign-in.
- When someone unlocks for the first time with a password that breaks the admin rules, ask
  them to choose a longer one there and then. We store only a hash, so this is the only
  moment the node can tell.
- **Settings** asks a locked admin for their password in place. If the lock closes while a form
  is open, ask again and then send the same form. Never lose what was typed.
- Show that admin access is unlocked, with a **Lock now** button.
- Teach "the last admin cannot be disabled" about the role, and apply it to removing the role.
  It must keep counting the master key, and nodes with `AUTH_MODE=storage`, which ignore it.
- Log every grant, removal, unlock and refusal by account ID. Never a name or a password.

**Docs:** record the reversed decision in `member-sign-in-security.md` and
`route-authorization.md`. Update `roles-and-permissions.md`.

**Done when** one test runs every admin route as a member, a locked admin, an unlocked admin,
an expired unlock and a removed admin, and only the unlocked one gets through.

### 3. Retire admin grants

Closes a hole: today an admin **grant** gives a member's ordinary password session full admin
access through the API, with no second check.

- Refuse to issue a grant that contains `admin`, in its permissions or its minimum
  permissions, including the self-issued edge grants.
- Stop honouring existing ones. At startup, log how many there are and whose. List those
  people to admins under **People → Members**, with **Make admin** beside each.
- Never convert one automatically.
- Leave `coordinate`, `publish` and every other grant alone.

**Done when** a stored admin grant from 0.19 gives no access after the upgrade, and an admin
can see who was affected.

### 4. Add a person, and reset links

- **Settings → Keys & accounts:** replace **Create account** with **Add a person**: a display
  name in, a link out, shown once.
- Accounts that cannot sign in are marked **Cannot sign in yet**, with **Create setup link**.
  Members get **Create reset link**.
- A `/setup` page with the same username, password and recovery-code steps as sign-up. An
  expired, used or revoked link says so, and who to ask.
- The person's identity is made when they use the link, not before.
- API and `ohm identity setup-link create`, `list` and `revoke`.
- The recovery page and `join-a-node.md` tell people who lost both their password and their
  recovery code to start again. Point them to an admin instead.
- Creating organisations stays possible, but moves to **Settings → Spaces**.
- Give setup links their own per-address limit, and count them in the sign-up numbers.

**Done when** a member with no password and no recovery code gets back in with a link, keeps
their records, and can see that a link was used.

### 5. The first admin

- The installer ends by printing a setup link instead of telling people to paste the admin
  key. It still says where the key is saved.
- It prints a link only when the node has no admin, so that an upgrade does not hand out a new
  way in.
- Compose and Azure nodes run `ohm identity setup-link create --admin` with the master key.
- Existing nodes: sign in as a normal member, then use the master key once to make that
  account an admin.
- The account becomes an admin when the link is **used**, not when it is created.
- `make install-check` follows the printed link and unlocks Settings.

**Docs:** `run-your-own-node.md`, `deploy-a-node-on-azure.md`, `get-a-write-key.md`,
`signing-in-accounts-and-keys.md`, and `RELEASE.md` for our own node.

**Done when** someone installs a node and configures its storage without pasting a key.

### 6. Scripts

- Replace **Create key** in Settings with **Add a script**: a name, read or write, and when the
  key expires. The key is shown once.
- **Replace key** and **Disable** for each script. Warn on the page when a key expires within
  14 days. Today a script simply stops.
- List keys made before this as **Older keys**, with their owner. That needs the owning account
  in the key list, which the API does not return today.
- API and `ohm identity scripts add`, `list`, `replace-key` and `disable`.
  `ohm identity keys create` works as before.
- Check every place that asks what kind of an account it has, starting with matching's
  members filter.

**Done when** two scripts on one node cannot change each other's records, and replacing a key
loses nothing.

### 7. Prove the upgrade, then release

- Rehearse on a copy of a 0.19 node that has a master key, admin keys, an admin grant, a
  member, an account nobody can sign in to and older script keys. Check each against the
  tables above.
- Rehearse going back to 0.19.2. It should ignore the new objects. Check that it can still
  list accounts when some are of the new `service` kind.
- Extend the new-visitor test: open a setup link, unlock, change a setting, lock.
- Try it with a few people who have never run a node.

**Rehearsed 2026-12-31**, on throwaway nodes going 0.19.2 → new → 0.19.2 → new over the same
data: once with two server processes, and once with the installer and the published 0.19.2
images, as far as going back. Accounts, records, passwords and keys survived each step. One
thing was not expected: after going back, an old admin grant gives admin again. The new
version now shows the identifier needed to revoke it, and
[the upgrade guide](../../docs-site/docs/guides/upgrades-and-backups.md#from-0200-to-0192) says to.

## Risks

| Risk | What limits it |
|---|---|
| Nobody can administer the node after upgrading | The master key and admin keys keep working. Slice 7 rehearses it |
| An admin uses a reset link to get into someone's account and read private records | It cannot be done unseen: see [decision 2](#also-decided) |
| Two server processes accept one link at the same moment | The object store cannot create "only if absent", so a very small window remains. Sign-up has the same one |
| Someone finds an unlocked, unattended browser | 30 minutes without use, **Lock now**, and the password again for links and roles |
| A new admin route skips the check | The existing build check that every changing route declares its permission |

## Also decided

1. **An admin who uses their recovery code stays an admin.** It is logged. The new password
   must meet the admin rules, and they must still unlock with it. The code comes from the same
   random generator as our keys, so it is not the weak point.
2. **People are told when an admin's reset link was used on their account.** An admin cannot
   read other people's private records, and outside crisis mode there is no exception. A reset
   link gets around that, because whoever opens it becomes that person. We cannot prevent it,
   so we make it visible: a lasting note on their account page and at their next sign-in,
   saying when the link was used and which admin made it. The node keeps this as a plain
   record. The signed kind used in crisis mode needs a node identity, which ours lacks.
   `join-a-node.md` promises today that nobody who runs the node can open an account, so
   slice 4 must correct it.
3. **An unlocked admin session cannot create an admin key.** Such a key would outlive the
   4-hour limit, and even the admin's own removal. The master key or another admin key still
   can. Removing someone's role also revokes the admin keys on their account.
4. **Links last** 7 days for a new person, and 24 hours for a reset and for the first admin.

## Not in this plan

- Passkeys (#586), and creating accounts for whole groups.
- Limits on what each admin can do. An admin can do everything, as now.
- A content security policy, which limits what an injected script can do. The site has none
  today. It belongs at the top of the security audit that follows this work.
- Rate limits shared between server processes.

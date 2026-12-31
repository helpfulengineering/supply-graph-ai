---
title: Get a write key
area: identity
surface: api
---

# Get a write key

Reading OHM needs nothing. Browsing designs, searching facilities, running a
match — all of it works with no credential at all. **Writing is the part that
needs you to be someone**: saving a facility, adding a design, importing a
collection.

**In the web interface, you do not need a key.** You need an account:
[Signing in, accounts and keys](signing-in-accounts-and-keys.md) says which is
which. This page is about getting a key on a node you run.

## Which node are you writing to?

Two very different situations, and the difference matters more than anything
else on this page.

**Someone else's node** — [create an account](join-a-node.md) there, then
[create a key on your account page](signing-in-accounts-and-keys.md#a-key-for-a-script).
You do not need the rest of this page.

**Your own node** — you already have everything you need. The rest of this page
is for you.

## First, a warning worth reading

`API_KEYS` is not, on its own, a switch that turns write protection on.

Whether writes are checked depends on the node's **posture**, which comes from
`ENVIRONMENT`:

| `ENVIRONMENT` | Anonymous write | Why |
|---|---|---|
| `development` (the default) | **Accepted** | Dev and test flows stay frictionless |
| `production` | Rejected, `401` | Write auth enforced |

That first row surprises people. On a development node, an anonymous `POST`
succeeds **even with `API_KEYS` set** — the key is accepted if you send it, and
not required if you don't.

So if your node is reachable by anyone but you, setting a key is not enough:

```bash
ENVIRONMENT=production
```

Crisis and shielded security modes always enforce writes, whatever `ENVIRONMENT`
says. See [Security Modes](https://github.com/helpfulengineering/supply-graph-ai/blob/main/docs/architecture/security-modes.md).

!!! note "One more thing production needs"

    A node in `production` refuses to start without `OHM_ENCRYPTION_SALT` and
    `OHM_ENCRYPTION_PASSWORD`, which protect stored language-model credentials.
    Generate them once:

    ```bash
    echo "OHM_ENCRYPTION_SALT=$(openssl rand -hex 16)" >> .env
    echo "OHM_ENCRYPTION_PASSWORD=$(openssl rand -hex 32)" >> .env
    ```

    Without them the container exits on boot with a message naming both.

## Step 1 — the bootstrap credential

To run the node from the browser you do not need this page:
[set up the first admin](run-your-own-node.md#the-first-admin) and sign in. This is for
scripts and the API.

A new node has no users, so the first credential comes from the environment. `install.sh`
has already made one: it is `API_KEYS` in `~/.ohm/<name>-secrets.env`. With Compose:

```bash
echo "API_KEYS=$(openssl rand -hex 32)" >> .env
docker compose up -d
```

Check it worked. `whoami` tells you who the node thinks you are:

```bash
curl -s http://localhost:8001/v1/api/identity/whoami \
  -H "Authorization: Bearer $YOUR_API_KEY"
```

```json
{
  "key_id": "00000000-0000-0000-0000-000000000000",
  "name": "Environment Key",
  "permissions": ["read", "write", "admin"],
  "account_id": "00000000-0000-0000-0000-000000000001",
  "subject_did": null
}
```

The all-zero `key_id` is the tell: this credential comes from the environment,
not from storage. It carries `admin`, so it can create everything else.

Without a token the same call returns:

```json
{"detail":"Missing authentication token. Expected 'Authorization: Bearer <token>' header"}
```

## Step 2 — add a script { #add-a-script }

You *can* write with the bootstrap token. You should not, for the same reason
you don't hand out the root password: it is admin-scoped, it lives in your
`.env`, and rotating it means restarting the node.

Add each script instead. It gets its own account and its own key:

1. Open **Settings → Keys & accounts**.
2. Under **Scripts**, give it a name, say whether it reads or also writes, and choose how
   long its key lasts.
3. Choose **Add a script** and copy the key. It is shown once: the node keeps a hash, not
   the key.

```bash
ohm identity scripts add --name facility-editor --access write --days 90
```

Or over the API:

```bash
curl -s -X POST http://localhost:8001/v1/api/identity/scripts \
  -H "Authorization: Bearer $YOUR_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"name": "facility-editor", "access": "write", "days": 90}'
```

```json
{
  "id": "5b0f6f0e-3c0e-4a53-9c1e-0a6f7f0f6b1d",
  "name": "facility-editor",
  "access": "write",
  "created_at": "2027-01-04T04:04:08.532361",
  "disabled": false,
  "key_expires_at": "2027-04-04T04:04:08.532361",
  "key_last_used_at": null,
  "token": "cG0D1wKnYMwClHWv-Xw4yLYEwhhVyEWEfOdf3R5kD3Q"
}
```

What a script can and cannot do:

- It reads what any signed-in member can, `members` records included.
- It changes only the records it made. Two scripts cannot touch each other's.
- It cannot be an admin, sign in to the website, coordinate, publish for an organisation,
  or make itself another key.
- It is not a member. Its facilities are left out when someone matches against
  [member facilities only](find-who-can-build-it.md).

The longest a key can last depends on the node: 180 days in `peacetime`, 365 in `crisis`,
30 in `shielded`. That is also what you get if you leave `--days` out.

A script that has to act as **you**, on records you made, needs
[a key of your own](signing-in-accounts-and-keys.md#a-key-for-a-script) instead. One that
runs the node, such as a nightly settings check, needs an admin key:
`ohm identity keys create --name NAME --permission admin`.

## Step 3 — use it

Send it as a bearer token:

```bash
curl -s -X POST http://localhost:8001/v1/api/okw/create \
  -H "Authorization: Bearer $WRITE_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"content": {
        "name": "Lab Test Workshop",
        "location": {"address": {"city": "Portland", "country": "US"}},
        "facility_status": "Active"
      }}'
```

`201` and the stored facility comes back with its `id`. Note the `content`
wrapper — the facility goes inside it.

To use the key in the web interface instead of an account, open **Sign in** and
choose **Use an admin or script key**, which leads to **Settings → Session**.
Paste the token there and the browser sends it for you until you close the tab.

If the node refuses the token you paste, the Session page says so and gives the
reason the node returned: not recognised, revoked, expired, or not shaped like a
key. It keeps saying so until you save another key or press **Clear session**.

## Step 4 — keep it working, and stop it when you're done

A script stops when its key expires. **Settings → Keys & accounts** warns you from 14 days
before. Choose **Replace key**, and give the script the new one:

```bash
ohm identity scripts list                      # shows when each key expires
ohm identity scripts replace-key SCRIPT_ID     # prints a new key
ohm identity scripts disable SCRIPT_ID
```

- **Replacing** stops the old key at once, so do it when you can update the script. The
  script keeps its account, so its records stay its own. The new key lasts as long as the
  old one did, unless you give `--days`. Do this if a key leaks, too.
- **Disabling** is for good. Its key gets a `401` from then on, and its records stay.

### Keys from before 0.20.0

They are under **Older keys**, with the account each belongs to, and they still work. There,
too, are the keys people made for themselves. A key that belongs to **the node itself**
shares its records with every other key that does, so scripts using those can change each
other's.

To move a script over, add it under **Scripts**, give it the new key, then revoke the old
one. Records it made before stay with the old owner, and the script cannot change them. If it
has to keep changing those, leave it on its old key.

## What to expect, in one table

Measured on a node running 0.11.1 with `ENVIRONMENT=production`:

| Request | Result |
|---|---|
| Read, no credential | `200` — reads are open |
| Write, no credential | `401` |
| Write, invalid token | `401` |
| Write, valid write key | `201` |
| Write, revoked key | `401` |

On `ENVIRONMENT=development`, the second row is `201` instead. If that is not
what you want, see the warning above.

## Where to go next

- [Use the OHM API](use-the-api.md#authenticating) — the wider API surface
- [Run your own node](run-your-own-node.md#before-anyone-else-can-reach-it) — securing a node before it is reachable
- [Who can see your data](who-can-see-your-data.md) — visibility, which is a separate question from write access

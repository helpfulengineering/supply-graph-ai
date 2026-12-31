---
title: Upgrade and back up a node
description: What a node's state is and where it lives, how to copy it, and how to upgrade without losing the secrets that read it.
area: selfhost
surface: selfhost
---

# Upgrade and back up a node

Nobody upgrades your node for you, and OHM has no `upgrade` or `backup` command.
Both are things you do with Docker. This page is what to copy, what to keep, and
what goes wrong if you skip either.

**Do the backup first, every time.** An upgrade replaces containers, and the one
mistake that is hard to undo is losing the secrets in the next section.

## What a node's state is

A node keeps four kinds of thing. They live in different places, and losing each
costs something different.

| What | Installer node | Compose node |
|---|---|---|
| **Records**: designs, facilities, packages, who may see them, accounts, and members' signing keys (encrypted) | `<data dir>/objects` | the `ohm-storage` volume, at `/app/storage` |
| **Saved storage settings** (which backend, and its credentials) | `<data dir>/config/storage-config.json` | the same volume, under `config/` |
| **The node's own identity** and who it follows, once federation is on | `<data dir>/federation` | the same volume, under `federation/` |
| **Secrets**: the admin key and the encryption pair | `~/.ohm/<name>-secrets.env` (`<name>` is `ohm` unless you set `OHM_NAME`), outside the data dir | your `.env` file |

`<data dir>` is `~/.ohm/node` unless you set `OHM_DATA_DIR` when you installed.

Choices you make in the app, such as who may sign up and who may use the language
model, are stored with the records, so they go wherever the records go.

Three things follow from that table.

- **For a node on local storage, copying the data directory (or the volume) is the
  whole backup.** Records, settings and keys are all inside it.
- **For a node on cloud storage, the records are in your bucket, not in the data
  directory.** Back the bucket up with your provider's own tools (versioning,
  snapshots). You still need the data directory: the settings and the node's own
  identity are not in the bucket.
- **Compose's Redis holds queued work, not data.** You don't back it up. See
  [running imports](#running-imports).

!!! warning "A backup of the data directory contains private signing keys"

    The node's own key under `federation/` is not encrypted, so anyone who can read
    your backup can sign as your node. Members' keys are encrypted with the
    [encryption pair](#the-secrets-and-why-they-matter-more-than-the-data), so keep
    that somewhere else. A node set up before 0.18.2 also has unencrypted copies of
    members' keys in `federation/identities/`
    (see [members' signing keys](#members-signing-keys)).
    Keep backups somewhere only you can read, not in a bucket shared with other
    people or tools.

## The secrets, and why they matter more than the data

The node needs two secrets that are not in the data directory:

- **The admin key.** It can change everything on the node. It is your way back in if no
  admin can sign in.
- **The encryption pair**, `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`. They
  protect **members' signing keys**, the **LLM provider keys** you add in Settings,
  and the **credentials for cloud storage**. Change either value and the node can no
  longer read those.

What happens when the encryption pair changes depends on what you had stored:

| You had | After the pair changes |
|---|---|
| Members | They can sign in and still own their records, but new work is saved unsigned, and nobody new can be given an identity that lasts. Put the old pair back. If it is gone, see [members' signing keys](#members-signing-keys). |
| An LLM provider key | The node reports that stored credential as one it can't decrypt. Add the key again in Settings. |
| **Cloud storage** | The node can't read the saved credentials, logs `Could not decrypt storage credentials … Falling back to the environment`, and **starts anyway on whatever storage its environment names**, which is local disk. `/health` reports `"status": "degraded"` with the reason in `storage.config_error`. Your data isn't gone. It is in the bucket, and the node isn't looking at it. |

The last row is the dangerous one. The node still answers, so it is easy to carry on.
Anything created while the node is in that state is written to local disk, not to
your bucket, and you then have data in two places. If `/health` says `degraded` or
you see that log line, stop creating things, and put the node back on your bucket
(see [if the secrets are lost](#if-the-secrets-are-lost)).

### Where yours are

- **Compose:** `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD` are in your `.env`
  (and the admin key is `API_KEYS`). Copy that file with your backup. It is already
  stable across upgrades.
- **Installer:** the installer generates all three and saves them in
  `~/.ohm/<name>-secrets.env`, readable only by you (`OHM_SECRETS_FILE` moves it).
  It is kept **outside** the data directory on purpose: the container owns that
  directory, and a backup of it would carry the keys next to the data they encrypt.
  A reinstall reuses the file, so the node comes back with the same admin key and
  the same encryption pair. Back it up, but not in the same place as the data.

If you installed **before** the installer kept them, they exist only on the running
container. Read them off once, and hand them to the installer the next time you run
it (see [Upgrade an installer node](#upgrade-an-installer-node)):

```bash
docker inspect ohm-api --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -E '^(API_KEYS|OHM_ENCRYPTION_)'
```

Treat that output like the admin key itself. If you named your node with
`OHM_NAME`, replace `ohm-api` with `<name>-api`.

### Members' signing keys

The node holds a signing key for each member, and signs what they publish with it.
Since 0.18.2 those keys are stored with the records, encrypted with the encryption
pair, so they survive replacing the server.

- **Upgrading from an older version.** The node copies the keys from
  `federation/identities/` when it starts, and logs how many. The originals stay
  there so you can still go back. Once you have a backup of the encryption pair and
  don't plan to go back, you can delete that folder.
- **A node with no encryption pair** keeps the keys unencrypted in that folder, and
  logs a warning at each start. Set the pair and restart to move them.
- **If the encryption pair is lost for good**, the keys can't be recovered. Give each
  affected member a new identity with
  `ohm identity identities create --account-id <id> --kind person --name "<name>"`.
  They keep their account and records. Work they already signed still names the old
  identity.

A new identity doesn't carry roles over. Give coordinators their role again, and ask
organisation admins to affiliate the member again.

## Back up

Stop the node first. The records are plain files, and a copy taken while the API is
writing can be inconsistent.

### Installer node

```bash
docker stop ohm-api ohm-web
tar czf ohm-backup-$(date +%F).tgz -C ~/.ohm node
docker start ohm-api ohm-web
```

The secrets file, `~/.ohm/ohm-secrets.env`, is not in that archive on purpose. Copy it
separately, somewhere else.

Use your own path in place of `~/.ohm` if you set `OHM_DATA_DIR`. If `tar` reports
permission errors, the files belong to the container's user, not yours. Run it with
`sudo`.

### Compose node

Compose keeps the data in a named volume. Find its real name (Compose puts the
project name in front), then copy it out with a throwaway container:

```bash
docker volume ls | grep ohm-storage
docker compose stop
docker run --rm -v <that-volume-name>:/data -v "$PWD":/backup alpine \
  tar czf /backup/ohm-storage-$(date +%F).tgz -C /data .
docker compose start
```

Also copy your `.env`.

!!! danger "`docker compose down -v` deletes the volume"

    `docker compose down` keeps your data. Adding `-v` removes the named volumes,
    including `ohm-storage`, and everything in it with them. Take a backup before
    you run any `down` you aren't sure about.

### Check a backup by restoring it

A backup you haven't restored is a guess. The cheap test is to restore it into a
second, separate node: extract it into a different directory, then install a node
that points at that directory, under another name and on other ports.

```bash
mkdir ~/ohm-restore-test && tar xzf ohm-backup-<date>.tgz -C ~/ohm-restore-test
OHM_DATA_DIR=~/ohm-restore-test/node OHM_NAME=ohm-test \
  OHM_PORT=9080 OHM_API_PORT=9001 sh install.sh
```

The test node starts with new secrets, so it proves the **records and keys** came
back, not the encrypted credentials. That is expected. Compare what it reports with
the original (see [after an upgrade](#after-an-upgrade)), then remove it with
`docker rm -f ohm-test-api ohm-test-web`.

## Upgrade

Take a backup, and let any [running imports](#running-imports) finish. Then follow
the section for how you run the node.

### Upgrade a Compose node

Compose pins the image tag to a release, so nothing changes until you ask it to. The
default tag is written in `docker-compose.yml` and moves with the repository.

```bash
git fetch --tags
git checkout v<version>       # the release you want; the file's default tag comes with it
docker compose pull
docker compose up -d
```

Update the clone as well as the images: the compose file and the image are released
together, and a new image can expect settings an old file doesn't pass. If you track
the main branch instead, `git pull` does the same job, but main can be ahead of the
latest published image.

You can also choose the image version yourself with `OHM_VERSION`.
`OHM_VERSION=0.10` follows patch releases of 0.10; `OHM_VERSION=0.10.2` stays put.

Your `.env` is read again on each `up`, so the secrets carry over.

### Upgrade an installer node

The installer is for installing. It has no upgrade mode: if it finds a container
with the same name, it stops and tells you to remove the old node first. Removing
the containers keeps your data, and the installer **keeps and reuses the node's
secrets**, so what was saved with them stays readable.

```bash
docker rm -f ohm-api ohm-web
OHM_DATA_DIR=<your data dir> sh install.sh
```

The second run prints `Credentials: reused from …`, and the admin key stays the same.
Everybody signs in as before. If the node has no admin yet, the installer prints a
[setup link](run-your-own-node.md#the-first-admin). It makes a new account. To
[make the account you already have an admin](manage-people.md#make-someone-an-admin)
instead, do that, then choose **Cancel link** beside **Admin** under **Settings → Keys &
accounts**, because the link works for a day if nobody cancels it.

!!! warning "A node installed by an older installer"

    Older installers kept nothing. If your data directory holds saved storage
    settings (`config/storage-config.json`) and there is no secrets file, the
    installer **refuses to run** rather than mint a new pair, because the new pair
    could not read those settings and the node would start on local disk. Pass it the
    pair the node already runs on, once. Read them as in
    [Where yours are](#where-yours-are), then:

    ```bash
    docker rm -f ohm-api ohm-web
    OHM_ENCRYPTION_SALT=<salt> OHM_ENCRYPTION_PASSWORD=<password> API_KEYS=<admin key> \
      OHM_DATA_DIR=<your data dir> sh install.sh
    ```

    They are saved from then on. If you leave `API_KEYS` out, the installer mints a
    new admin key and keeps your encryption pair.

If the secrets file is incomplete, the installer stops and says so. Restore it from
your backup. Don't delete it to get a fresh set.

Reinstalling takes the latest release unless you pin one: `OHM_VERSION=<version> sh install.sh`.

### After an upgrade

Check three things before you trust it.

1. **It's the version you meant to run, and storage is the storage you meant.** The
   health endpoint reports both:

   ```bash
   curl -s http://localhost:8001/health
   ```

   `version` and `build` tell you what is running. The `storage` block names the
   provider and container and gives object counts under `okh/` and `okw/`.
   **Compare those counts with what you saw before the upgrade.** A count that
   dropped to zero on a node that had data means it is looking at the wrong place.
   `restart_required` inside that block should be `false`, and `status` should be
   `ok`. `degraded` means the saved storage settings can't be used; the reason is in
   `storage.config_error`.
2. **It started from your saved settings.** `docker logs ohm-api` should contain
   `Using persisted storage configuration (provider=…)` for a node you've switched
   to cloud storage. If you see `Could not decrypt storage credentials` instead
   (`/health` says `degraded`), go to [if the secrets are lost](#if-the-secrets-are-lost).
3. **It's ready.** `http://localhost:8001/health/readiness` reports `ready` once
   storage and the matching service are up. The first start after an upgrade can
   take a while.

### Roll back

If an upgrade goes wrong, restore the backup you took and start the version you came
from. Don't count on being able to start an older version against data that a newer
one has written to: except for the case below we haven't tested that, so the backup is
your way back.

#### From 0.20.0 to 0.19.2

We have rehearsed this one on the same data. Accounts, records, passwords, recovery codes
and keys keep working, and what 0.20.0 added is waiting if you upgrade again. While you
are on 0.19.2:

- **Admins need an admin key.** 0.19.2 does not know the admin role. The key is
  `API_KEYS` in your [secrets file](#where-yours-are).
- **Old admin grants work again.** Before going back, look under **No longer admins** in
  **People → Members**. For each person there, copy the identifier that starts with
  `did:key:` and revoke their `admin` grant, under **Settings → Grants** or with:

    ```bash
    ohm identity accounts list                      # shows the same identifiers
    ohm identity grants list --subject-did DID
    ohm identity grants revoke GRANT_ID
    ```

    If you have already gone back, revoke the grant and then restart the node.
- **[Scripts](get-a-write-key.md#add-a-script) stop.** Their keys get `401`, and 0.19.2
  leaves them out of its lists. Keys from before 0.20.0 work.
- **Setup and reset links do not open.**

## If the secrets are lost

You have the data and not the encryption pair. Nothing in your bucket or data
directory has been lost. The node just can't read what it needs.

1. **Start creating nothing** until storage is right. The node may be writing to
   local disk.
2. **Put the node back on your bucket.** Open `/settings/storage` and switch to the
   provider and container you were using, entering its credentials again. This is a
   switch, not a migrate: you want the node to read the bucket that already has your
   data, not copy anything into it. See [switching in the
   panel](configure-storage.md#switching-in-the-panel). Then check `/health` again.
   The object counts should be back.
3. **Re-add LLM provider keys** in Settings. See [configure an LLM](configure-an-llm.md).
4. **Save the new secrets** (see [where yours are](#where-yours-are)).

Anything written while the node was on the wrong storage is still on the node's
local disk (for an installer node, the `objects/` folder of its data directory). It
is not in your bucket. Copy it across yourself once you've confirmed that's what you
want.

## Running imports

A node started with Compose runs imports as background jobs in the worker. An import
that's running when you stop the worker doesn't resume when you start it again. Let
running imports finish before you stop the stack, and start again any that were
interrupted. The installer's node has no worker and no Redis.

## On a cloud deployment

If you deployed with the Azure files in this repository, they keep the encryption
pair as secrets rather than generating it per container, and they put the node's own
identity on a file share that outlives each revision. Storage settings saved in the app
are still on the container's own disk, so set those through the environment, as the
files do.

A cloud node on a version before 0.18.2, with no lasting disk for `federation/`, keeps
its members' keys on the container's own disk, and the upgrade itself replaces that
container. Copy them out first: see
[deploy a node on Azure](deploy-a-node-on-azure.md#identity-keys).

However you deploy, the node logs an error for each of these:

| The log says | It means | What to do |
|---|---|---|
| `… member(s) have no identity on this node …` | An older version kept their keys on a disk that is gone | If you have a backup of `federation/`, restore it and restart before they sign in. Otherwise nothing: each gets a new identity at their next sign-in or recovery, and [roles must be given again](#members-signing-keys) |
| `… identity key(s) cannot be decrypted …` | The encryption pair is not the one they were saved under | Put the old pair back and restart. See [members' signing keys](#members-signing-keys) |
| `Members' identity keys are kept unencrypted in …` | The node has no encryption pair | Set `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`, and restart |
| `Sign-ups refused: cannot read the sign-up setting` | The node lets nobody new in rather than guess. It logs this whenever someone tries, not only at the start | Fix storage, or [choose who may join](manage-people.md#who-may-join) again |

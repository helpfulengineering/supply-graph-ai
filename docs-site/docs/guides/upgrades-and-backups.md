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
| **Records**: designs, facilities, packages, and who may see them | `<data dir>/objects` | the `ohm-storage` volume, at `/app/storage` |
| **Saved storage settings** (which backend, and its credentials) | `<data dir>/config/storage-config.json` | the same volume, under `config/` |
| **The node's identity and its people's signing keys** | `<data dir>/federation` | the same volume, under `federation/` |
| **Secrets**: the admin key and the encryption pair | **only on the running container** | your `.env` file |

`<data dir>` is `~/.ohm/node` unless you set `OHM_DATA_DIR` when you installed.

Three things follow from that table.

- **For a node on local storage, copying the data directory (or the volume) is the
  whole backup.** Records, settings and keys are all inside it.
- **For a node on cloud storage, the records are in your bucket, not in the data
  directory.** Back the bucket up with your provider's own tools (versioning,
  snapshots). You still need the data directory: the settings and the identity keys
  are not in the bucket.
- **Compose's Redis holds queued work, not data.** You don't back it up. See
  [running imports](#running-imports).

!!! warning "A backup of the data directory contains private signing keys"

    The identity files under `federation/` hold plaintext private keys. Anyone who
    can read your backup can sign as your node and as the people it holds keys for.
    Keep backups somewhere only you can read, not in a bucket shared with other
    people or tools.

## The secrets, and why they matter more than the data

The node needs two secrets that are not in the data directory:

- **The admin key.** It is how you sign in as the node's administrator.
- **The encryption pair**, `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`. The
  two things we found them protecting are the **LLM provider keys** you add in
  Settings and the **credentials for cloud storage**. Change either value and the
  node can no longer read those.

What happens when the encryption pair changes depends on what you had stored:

| You had | After the pair changes |
|---|---|
| Local storage, no LLM key | Nothing. Neither is encrypted, so nothing is lost. |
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
- **Installer:** the installer generates all three and starts the container with
  them as environment settings. It prints the admin key once. **It never shows you
  the encryption pair and doesn't save it to a file.** They exist only on the
  running API container.

If you installed with the installer and want to be able to rebuild the node, read
them off the container now, into a file only you can read:

```bash
umask 077
docker inspect ohm-api --format '{{range .Config.Env}}{{println .}}{{end}}' \
  | grep -E '^(API_KEYS|OHM_ENCRYPTION_)' > ~/ohm-node-secrets.env
```

Treat that file like the admin key itself, and keep it with your backup but not in
the same place as the data. If you named your node with `OHM_NAME`, replace `ohm-api`
with `<name>-api`.

## Back up

Stop the node first. The records are plain files, and a copy taken while the API is
writing can be inconsistent.

### Installer node

```bash
docker stop ohm-api ohm-web
tar czf ohm-backup-$(date +%F).tgz -C ~/.ohm node
docker start ohm-api ohm-web
```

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
with the same name, it stops and tells you to remove the old node first.

!!! warning "Reinstalling replaces the admin key and the encryption pair"

    Every run of the installer generates a new admin key and a new encryption
    pair. It can't be given your old ones. The data directory is kept, so your
    records and your identity keys survive a reinstall. The encrypted credentials
    do not survive it, for the reason in [the secrets section](#the-secrets-and-why-they-matter-more-than-the-data).

Whether that matters depends on what you have stored:

- **Local storage and no LLM key:** it doesn't. Remove the old containers, run the
  installer again with the same `OHM_DATA_DIR`, and save the new admin key.

  ```bash
  docker rm -f ohm-api ohm-web
  OHM_DATA_DIR=<your data dir> sh install.sh
  ```

- **An LLM key or cloud storage:** the new node can't read what the old one
  saved. Plan to re-enter the credentials afterwards, as in
  [if the secrets are lost](#if-the-secrets-are-lost). A saved copy of the old pair
  (from [above](#where-yours-are)) is what you would need to keep those credentials
  readable if you start the container yourself instead of through the installer. The
  `docker run` flags it uses are in `install.sh`.

The installer can't currently keep your secrets across a reinstall, which is why
this is more work than a Compose upgrade.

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
one has written to: we haven't tested that, so the backup is your way back.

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
pair as secrets rather than generating it per container. They declare no persistent
volume, though: the saved storage settings and the identity keys sit on the
container's own disk. We haven't tested whether they survive a new revision, so
don't assume they do. Take a copy of the identity keys before an upgrade, and read
[deploy a node on Azure](deploy-a-node-on-azure.md) first.

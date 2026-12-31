---
title: Troubleshooting
description: Messages a node and its installer print, what each one means, and what to do about it.
area: selfhost
surface: selfhost
---

# Troubleshooting

Find the message you were shown, or the symptom you're seeing. Messages are quoted
exactly as the node prints them, so you can search this page for them.

Problems with one feature have their own table, and this page links to it rather
than repeating it: [configuring an LLM](configure-an-llm.md#troubleshooting),
[the site layer](enable-the-site-layer.md#troubleshooting), and
[federation](federation.md#when-it-does-not-work).

## Start with three checks

These answer most "is it up, and is it the node I think it is" questions.

```bash
docker logs ohm-api                          # what the API said; both install routes name it ohm-api
curl -s http://localhost:8001/health         # version, build, which storage it is using, object counts
curl -s http://localhost:8001/health/readiness   # "ready", or "not_ready" with the reason
```

`/health` answers `200` whenever the process is up, even if storage isn't. Read its
`storage` block: it names the provider and container the node is *actually* using,
and counts what it finds there. A node that "lost its data" is usually a node
looking in the wrong place.

## Which release is running

The footer of every page of the web interface says. It reads like `v0.17.0 ·
9ff79be`: the API's version, and the commit the build came from.

The web interface and the API are separate services and update separately, so the
footer reads each from where it is served. When both are on the same build it
shows that one build. When they are not, it shows both, in the warning colour:

```
v0.17.0 · API 9ff79be · web f9d6017
```

That means an upgrade reached one and not the other. Roll the one that is behind;
on a hosted node, a tag publishes new images but does not deploy them, so this is
what an unfinished deploy looks like. Hover the line for the full commits.

The same two facts are available without a browser:

```bash
curl -s http://localhost:8001/v1/api/utility/version   # the API: {"version": "...", "build": "..."}
curl -s http://localhost:8080/build-info.json          # the web interface: {"build": "..."}
```

A build of `unknown` means no commit was baked into that image, as in a local
build. It is shown, and never flagged as a mismatch.

## Installing

These come from `install.sh`. It stops at the first problem and prints what to do.

| You see | What it means | What to do |
|---|---|---|
| `Docker is not installed.` | The installer runs OHM as a container and found no Docker. | Install Docker, then run it again. |
| `Docker is installed but not running.` | The Docker daemon isn't up. | Start Docker Desktop, or the `docker` service. |
| `Port 8080 is already in use by another container.` | Another container publishes that port. | Free it, or pick others: `OHM_PORT=9080 OHM_API_PORT=9001 sh install.sh`. |
| `The API container failed to start.` | Docker refused to run it. A process that isn't a container holding a port gives this too. | `docker logs ohm-api`. |
| `A container named 'ohm-api' already exists.` | A node is already installed here. | To run a second one, give it another name and ports (`OHM_NAME=ohm-2 …`). To reinstall over it, remove the containers and run the installer again with the same `OHM_DATA_DIR`: it reuses the saved secrets. Read [Upgrade and back up](upgrades-and-backups.md#upgrade-an-installer-node) first if the node was installed by an older installer. |
| `Could not resolve the latest release.` | It couldn't reach `api.github.com`. | Check the network, or pin a version: `OHM_VERSION=<version> sh install.sh`. |
| `Could not pull <image>.` | The version doesn't exist, or Docker Hub isn't reachable from this host. | Check the version, then the network. |
| `The API did not become healthy within 180s.` | The API started and didn't answer `/health` in time. The installer has **removed** the container so you can run it again. | Run the image by hand to see why: `docker run --rm <image>`. On a slow machine, allow longer with `OHM_HEALTH_TIMEOUT=300`. |
| `The API is healthy but the web interface did not answer on port 8080.` | The API is up at `http://localhost:8001`. The web container isn't answering. | `docker logs ohm-web`. |

Compose fails to parse the file at all? It needs Docker Compose 2.24 or newer.
`docker compose version` tells you what you have.

## Starting

| You see | What it means | What to do |
|---|---|---|
| `Invalid production configuration: AZURE_STORAGE_ACCOUNT is required when STORAGE_PROVIDER=azure_blob` (or `AZURE_STORAGE_CONTAINER`, `AZURE_STORAGE_KEY`) | The node is in a production-like environment, you chose Azure Blob storage, and a required setting is missing. It refuses to start rather than run misconfigured. | Set the named variable. [Configure storage](configure-storage.md) lists them. |
| `Invalid production configuration: Unknown STORAGE_PROVIDER 'x'` | The provider name isn't one of `local`, `aws_s3`, `gcs` or `azure_blob`. | Correct `STORAGE_PROVIDER`. |
| `Invalid OHM_SECURITY_MODE '...'; expected peacetime, crisis, shielded` | The mode isn't one of the three. | See [Security modes](security-modes.md#startup-errors). |
| `Configuration problems (continuing in development, degraded): …` | The same storage problems as above, in a node that isn't production-like. It starts anyway, and storage won't work. | Fix what the message names. |
| `/health/readiness` answers `503` with `"status": "not_ready"` | Something it needs isn't up. The body has a `checks` object and an `errors` list naming what. | Read them. After a restart the matching service can take a while to load, so give it a minute before digging. |

!!! note "Outside `production`, problems are warnings"

    A node started with `ENVIRONMENT=development` carries on with a warning where a
    production node would stop. If the API is up and a feature doesn't work, read
    the log for a `Configuration problems` line before anything else. The installer
    sets `production`, while Compose defaults to `development`. See
    [Roles and permissions](roles-and-permissions.md#when-writes-need-a-key).

## Signing in and being refused

The messages for `401`, `403` and `404`, and what each means, are in
[Roles and permissions](roles-and-permissions.md#what-a-refusal-means). The two
that cause the most confusion:

- A **`404` on a design you know exists** can mean you aren't allowed to see it, not
  that it's gone. The node answers the same either way.
- A **`403` on a design that came in from another node** can be
  [ownership, not permissions](federation.md#what-arrives-and-who-can-see-it): the
  node's root admin key owns it, and other accounts don't.

- A **script that suddenly gets `401`** usually has an expired key. **Settings → Keys &
  accounts** shows which, and [**Replace key**](get-a-write-key.md#add-a-script) fixes it.

**`429` with `Rate limit exceeded`** and a suggestion to `try again after` a time:
you, or the address you're calling from, made too many requests in a minute. Wait
until the time it gives. A node syncing too often gets a different message, covered
in [federation](federation.md#when-it-does-not-work).

## Someone can't sign up, sign in or recover

Every attempt writes one line to the API's log. It says what was tried, how it
ended and why, and never who tried. Show them all, or only the ones that failed
through a fault on the node:

```bash
docker logs ohm-api 2>&1 | grep "Account attempt"
docker logs ohm-api 2>&1 | grep "Account attempt" | grep '"ERROR"'
```

```json
{"level": "INFO", "message": "Account attempt: sign_up refused (username_taken)", "request_id": "5f0c…", "action": "sign_up", "outcome": "refused", "reason": "username_taken", "status_code": 409}
```

`action` is `sign_up`, `sign_in`, `recovery`, `password_change`, or `setup_link` for a link
an admin sent. `outcome` is `succeeded`,
`refused` (the node said no) or `failed` (the node broke). If someone quotes a
reference from the page they saw, it is the `request_id`: search the log for it.

The API sends the same `reason` beside its message, so a program can read it.

| Reason | What it means | What to do |
|---|---|---|
| `username_taken` | Someone has that username | They choose another. |
| `username_invalid` | Not 3 to 32 letters, digits, dots, underscores or hyphens | They choose another. An email address is a common cause. |
| `password_too_short`, `password_too_long` | Not 10 to 256 characters, or 15 to 256 for an admin | They choose another. |
| `password_is_a_name` | The password is the username or display name | They choose another. |
| `password_common` | It is on the list of common passwords that comes with OHM | They choose another. A password already in use is never checked. |
| `no_password` | The account is used with a key and has no password to change | Nothing. |
| `admin_password_weak` | An admin unlocked with a password that is too short or common for an admin | They choose a longer one in the same form. |
| `admin_password_needed` | An admin's access is locked in that browser | They enter their password. |
| `registration_closed` | Sign-ups are closed | To admit particular people, [use `invite`](manage-people.md#who-may-join). If you did not close them, look for `Sign-ups refused: cannot read the sign-up setting`: the node closes when it cannot read your choice. |
| `invite_required` | They came without an invite link | [Send them one](manage-people.md#mint-an-invite). |
| `invite_unknown` | No such invite. The link was cut short, or belongs to another node | Send the link again, whole. |
| `invite_expired`, `invite_revoked`, `invite_used_up` | The link no longer works | Mint a new one. |
| `setup_link_unknown` | No such setup or reset link. It was cut short, a newer one replaced it, or it belongs to another node | Send the newest one again, whole. |
| `setup_link_expired`, `setup_link_used`, `setup_link_revoked` | The link no longer works | [Create a new one](manage-people.md#add-a-person). If they did not use it themselves, find out who did. |
| `wrong_credentials` | The username and password do not match, or the current password was wrong when changing it or unlocking admin access. For a sign-in, the log does not say which was wrong, or whether the username exists | They try again, or recover their account. |
| `recovery_code_unknown` | Not a current recovery code. Each works once, and using it issues a new one | They look for the newest one they saved. |
| `recovery_off` | The node is `shielded`, which has no self-service recovery | See [Security modes](security-modes.md). |
| `account_disabled` | An admin disabled the account | Nothing, if that was intended. |
| `rate_limited` | Too many attempts in a minute, from one address or for one username | They wait a minute. Many of these at once can be someone guessing passwords. If different people get it at the same time and the log shows one `client_ip` for all of them, set [`FORWARDED_ALLOW_IPS`](security-modes.md#settings-that-go-with-it), or [`OHM_PROXY_SECRET`](security-modes.md#when-the-website-reaches-the-api-over-the-internet) if they came through a website on another host. |
| `https_required` | A `shielded` node was opened at an `http://` address | Use the `https://` one. |
| `origin_not_allowed` | The form was sent from a page the node does not trust | Serve the web app from the node's own address, or add its address to `CORS_ORIGINS`. |
| `invalid_request` | A field was missing or not usable. The web app checks first, so this is usually a script | Compare the request with the API reference. |
| `server_fault` | The node broke. Nothing the person did | The lines with the same `request_id` say what. Storage is the usual cause: see [the three checks](#start-with-three-checks). |

A sign-up that fails part way is undone, so the person can try again with the
same username.

## Storage and credentials

| You see | What it means | What to do |
|---|---|---|
| The node came back after an upgrade or reinstall and your designs are missing | It is almost certainly looking at different storage than before. `/health` shows which, and the object counts. | [Upgrade and back up](upgrades-and-backups.md#after-an-upgrade) and [if the secrets are lost](upgrades-and-backups.md#if-the-secrets-are-lost). |
| `Could not decrypt storage credentials at <path> … The encryption material has probably changed. Falling back to the environment.` | The encryption secrets are not the ones the saved settings were encrypted with. The node started anyway, on whatever its environment names, and `/health` reports `"status": "degraded"` with this reason in `storage.config_error`. | [If the secrets are lost](upgrades-and-backups.md#if-the-secrets-are-lost). **Create nothing until storage is right.** |
| `Refusing to persist storage credentials under default encryption keys. Set OHM_ENCRYPTION_SALT and OHM_ENCRYPTION_PASSWORD (or OHM_ENCRYPTION_KEY) first` | You tried to save cloud credentials on a node that has no encryption secrets of its own. | Set them, restart, and save again. The installer sets them for you. |
| `Refusing to store LLM credentials under default encryption keys. Set OHM_ENCRYPTION_KEY, or OHM_ENCRYPTION_SALT and OHM_ENCRYPTION_PASSWORD, to non-default values.` | The same, for an LLM key. | The same. |
| `The key for did:key:… cannot be decrypted. Put back the OHM_ENCRYPTION_* values it was saved under.` | The encryption secrets changed after members joined. They can still sign in, but new work is saved unsigned. | Put the old values back and restart. If they are gone, see [members' signing keys](upgrades-and-backups.md#members-signing-keys). |
| You switched storage from the command line and nothing changed | The command-line switch takes effect on the next restart. `restart_required` in `/health` says whether one is pending. | [Configure storage](configure-storage.md#checking-whether-a-restart-is-pending). |

## Importing from GitHub

**The import fails with `Could not read <owner>/<repo> on GitHub: <reason>`.**

The importer asked the GitHub API for the repository and it refused. The reason is in
the message: rate limit or access refused (403), token rejected (401), repository not
found or private (404), or GitHub couldn't be reached.

The common one is GitHub's rate limit. Without a token, GitHub allows 60 requests
an hour, which doesn't last long. Set
`GITHUB_TOKEN` on the node (the limit becomes 5,000 an hour), restart it, and import
again. The node logs `GitHub authentication not found - using 60 requests/hour rate
limit` at startup when it has none. For the rest of the import route, see
[Import from a URL](import-from-a-url.md).

**A design imported from GitHub has the description `Mock repository description`,
a README that begins `# Mock Project`, or an MIT licence you didn't expect.**

Earlier versions answered a failed GitHub request with placeholder data and reported
the import as a success, so a design imported then may carry it. Check the licence
and the description of anything imported before this was fixed, and import it again
if they are wrong. Don't publish it as it is.

## Something else

- **An LLM isn't being used, or generation says "generated without an LLM":**
  [Configure an LLM](configure-an-llm.md#troubleshooting).
- **The site layer, telemetry, or the operator panels:**
  [Enable the site layer](enable-the-site-layer.md#troubleshooting).
- **Following a peer, syncing, or lists:**
  [Connect to other nodes](federation.md#when-it-does-not-work).
- **What the node is doing right now:** `docker logs ohm-api`. Add `-f` to follow it,
  and run the thing that fails in another window.

If none of that explains it, [open an issue](https://github.com/helpfulengineering/supply-graph-ai/issues)
with the output of `/health`, the relevant lines of the log, and the version you're
running. Take any key or secret out first.

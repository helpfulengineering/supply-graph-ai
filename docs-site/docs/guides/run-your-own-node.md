---
title: Run your own node
area: selfhost
surface: selfhost
---

# Run your own node

OHM was built to be self-hosted. The instance we run is a convenience for people
who don't want to run software — it isn't the product, and nothing has to pass
through it.

If you're here because your organisation can't put its data on infrastructure it
doesn't control, this page is the answer to that.

## Install it

You need Docker. Everything else the installer does for you.

```bash
# Download it and its checksum
curl -fsSLO https://www.openhardwaremanager.org/install.sh
curl -fsSLO https://github.com/helpfulengineering/supply-graph-ai/releases/latest/download/install.sh.sha256

# Check it is what we published
sha256sum -c install.sh.sha256

# Read it if you like, then run it
sh install.sh
```

We show it this way round on purpose. OHM exists to make supply chains
inspectable, and a project making that argument should not ask you to pipe a
remote script into your shell without looking at it. The checksum is published
with every release, the script is a few hundred lines, and reading it costs a
minute.

If you would rather have the one-liner, it is there:

```bash
curl -fsSL https://www.openhardwaremanager.org/install.sh | sh
```

Either form does the same thing, and asks nothing. On macOS, `shasum -a 256 -c`
replaces `sha256sum -c`.

### Then configure it

Installation and configuration are two steps, deliberately. The installer
finishes at a healthy node running on local storage; everything that needs a
decision happens afterwards, in the running node.

It ends with a **setup link**, and saves the node's admin key and encryption secrets in `~/.ohm/<name>-secrets.env`. Keep that file with your backups.

1. Open the link and choose a username and a password of at least 15 characters.
   Save the recovery code it shows. You are now the node's admin.
2. Go to **Settings → Storage** to point the node at real storage, if you want to.
   OHM asks for your password again first. Local storage works in the meantime, and
   switching later can migrate what is already there.

You do not need the admin key for any of this. Keep it for scripts and emergencies.

The link works once, for 24 hours. The installer prints one only while the node has no
admin, so a reinstall does not hand out a new way in. If yours ran out, get another as
in [The first admin](#the-first-admin).

Pin a version, or move the ports, with environment variables:

```bash
OHM_VERSION=0.11.1 OHM_PORT=9080 sh install.sh
```

### Or with Compose, from a clone

If you would rather read the whole stack before running it, or you want the
optional services:

```bash
git clone https://github.com/helpfulengineering/supply-graph-ai.git
cd supply-graph-ai
docker compose up
```

Either way the web interface is at `http://localhost:8080`, and the API is at
`http://localhost:8001`.

!!! note "Both paths keep the API on this machine"

    `install.sh` and `docker-compose.yml` both bind the API port to
    `127.0.0.1`, so `http://localhost:8001` works on the machine you set the
    node up on and the API is not reachable from anywhere else. Nothing is
    lost by this: the web interface proxies `/v1` itself, over the container
    network, which is why the browser never needs that port.

    To use the node as an API server from another machine, publish it
    deliberately:

    ```bash
    OHM_API_BIND=0.0.0.0 sh install.sh        # installer
    echo "API_BIND=0.0.0.0" >> .env           # compose
    ```

    Before you do, set `API_KEYS` and read the node's write surface — parts of
    it still accept anonymous calls, which is tracked and being closed.

No configuration file is needed to start. Published images are pulled rather than
built, so the first run is a download rather than a compile, and they're built
for both `linux/amd64` and `linux/arm64` — Apple Silicon included.

!!! note "Requires Docker Compose 2.24 or newer"

    Older versions fail to parse the file. `docker compose version` tells you
    what you have.

### What you just started

| Container | Does what |
|---|---|
| `ohm-frontend` | the web interface, and proxies the API so the browser sees one origin |
| `ohm-api` | the HTTP API |
| `ohm-worker` | runs imports in the background |
| `redis` | queues that work and caches results |

Four containers, one command. The worker is the reason
[importing from a URL](import-from-a-url.md) can run as a background job with
real progress instead of blocking an HTTP request — see
[running without the web interface](#running-without-the-web-interface) for why
that matters more than it sounds.

## The first admin

The installer does this for you. For a node started another way, or a setup link that
ran out, run the node's own `ohm` command. It needs `API_KEYS` to be set on the node.

```bash
# Compose
docker compose exec -u ohm ohm-api \
  sh -c 'OHM_API_KEY="${API_KEYS%%,*}" ohm identity setup-link create --admin'

# Installed with install.sh (the container is <name>-api)
docker exec -u ohm ohm-api \
  sh -c 'OHM_API_KEY="${API_KEYS%%,*}" ohm identity setup-link create --admin'
```

It prints `/setup#...`. Put your node's web address in front, such as
`http://localhost:8080/setup#...`, open it, and choose a username and password. The link
works once, for 24 hours. A new one replaces it. Do not share it: whoever uses it runs
the node.

Once the node has an admin, the command is refused. That admin
[makes others admins](manage-people.md#make-someone-an-admin).

**Already have an account on this node?** Make that one the admin instead:

```bash
docker exec -u ohm ohm-api sh -c 'OHM_API_KEY="${API_KEYS%%,*}" ohm identity accounts list'
docker exec -u ohm ohm-api \
  sh -c 'OHM_API_KEY="${API_KEYS%%,*}" ohm identity accounts make-admin ACCOUNT_ID'
```

## Before anyone else can reach it

**A node in its default configuration accepts anonymous writes.** Anyone who can
reach the port can create and delete designs. That is fine on a laptop and
dangerous on a public IP.

Closing that takes **two** settings, and this is the part that catches people:

```bash
echo "API_KEYS=$(openssl rand -hex 32)" >> .env
echo "ENVIRONMENT=production" >> .env
docker compose up -d
```

`API_KEYS` supplies the credential. `ENVIRONMENT` decides whether one is
*demanded*. Setting the key alone does not protect the node:

| `ENVIRONMENT` | Anonymous write | Why |
|---|---|---|
| `development` (the default) | **Accepted, even with `API_KEYS` set** | Keeps dev and test flows frictionless |
| `production` | Rejected, `401` | Write auth enforced |

A key on a development node is accepted when you send it and not required when
you don't — so if the node is reachable by anyone but you, `ENVIRONMENT` is the
setting that matters. The `crisis` and `shielded` security modes enforce writes
whatever `ENVIRONMENT` says.

Reads stay open in every posture. It is writes that are gated.

Requests carry the credential as `Authorization: Bearer <token>`, the same way
the CLI and web interface do. On a new node, use `API_KEYS` once to
[set up the first admin](#the-first-admin), then sign in as yourself. For scripts, see
[get a write key](get-a-write-key.md) for creating narrower, revocable keys from
it, which is what you want for anything beyond the first few minutes.

A node in `production` also refuses to start without `OHM_ENCRYPTION_SALT` and
`OHM_ENCRYPTION_PASSWORD`, which protect stored language-model credentials:

```bash
echo "OHM_ENCRYPTION_SALT=$(openssl rand -hex 16)" >> .env
echo "OHM_ENCRYPTION_PASSWORD=$(openssl rand -hex 32)" >> .env
```

Redis is deliberately **not** published to your host — nothing outside the stack
needs it, and an unauthenticated Redis reachable from the internet is a
well-known way to lose a server. The optional metrics container isn't started at
all unless you ask for it, and listens only on localhost when you do.

## Who may join

Registration (`open` / `invite` / `closed`), invite links, coordinators, and
the member inventory live under **People**. The full guide is
[Manage people on a node](manage-people.md) — including **People → Invites**,
**People → Members**, `ohm identity registration --set`,
`ohm identity invite mint` / `list` / `revoke`, and `ohm identity coordinate`.
Publishing designs for an organisation is
[Publish for an organisation](publish-for-an-organisation.md).

## Configuration

Everything else is optional. Copy the template when you want to change something:

```bash
cp .env.example .env
```

Non-secret defaults live in per-environment configuration files chosen by an
`ENVIRONMENT` setting; anything in `.env` or passed as an environment variable
overrides them.

Secrets — storage keys, API keys, language-model credentials — belong in `.env`
or your platform's secret mechanism, never in the configuration files.

### Storage

The default keeps everything on disk in a Docker volume, which is right for
trying it out and wrong for anything you care about.

For real use, point it at object storage — Azure Blob, AWS S3, and Google Cloud
Storage are all supported, each needing its provider's credentials in `.env`.

Because the provider is configuration rather than architecture, **where your data
lives is your decision, including which jurisdiction it sits in.** That is the
practical substance of the sovereignty claim elsewhere on this site.

In production configuration, the application deliberately **fails to start** on
missing or invalid storage settings rather than coming up in a state where it
looks healthy and silently isn't.

### A language model, if you want one

OHM works without one; you'll notice its absence in exactly one place, and
[Configure an LLM](configure-an-llm.md) covers the whole picture — including
running a local model with ollama and no cloud key at all.

Nothing needs enabling first. Add a provider key, through **Settings → LLM
providers** or `.env`, and it is used.

### Running in production

Set `ENVIRONMENT=production` and the node requires two more values before it will
start — `OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`, which encrypt stored
provider credentials. They're required whether or not you use a language model.
[Configure an LLM](configure-an-llm.md#running-in-production) explains why.

If your node already sets `LLM_ENCRYPTION_SALT` and `LLM_ENCRYPTION_PASSWORD`, it keeps working — those names are read when the `OHM_` ones are unset, and the node logs a notice once. The prefix changed because the same encryption now protects more than LLM credentials.

## Running without the web interface

To embed OHM in something you already run, start the API and worker and skip the
interface:

```bash
docker compose up ohm-api ohm-worker
```

Redis starts automatically because both depend on it. You get the full API at
`http://localhost:8001` with background imports working, and no web UI.

**Keep the worker even though nothing visible uses it.** Without it, importing
from a URL falls back to running inside the HTTP request — and on a real project
that takes minutes, not seconds. One mature repository we test against takes
around seven minutes, which is past nginx's default proxy timeout and most HTTP
client defaults. The worker is what makes import survive contact with a large
repository.

If you want the API without Redis at all, a single container works for small
repositories — see [using the API](use-the-api.md#running-a-node-just-for-the-api)
for that recipe and its limits.

## Federation is off by default

A fresh instance talks to nobody. It holds your records, serves your users, and
makes no outbound connections to peers.

(The hosted instance at openhardwaremanager.org is configured differently: it
answers federation *reads* so other nodes can identify it and see its public
catalog. It still follows nobody and syncs from nobody. That is a choice made
for that deployment, not the default you get here.)

Turn it on only when you actually intend to connect to other instances — at which
point you decide who to follow, and what leaves your instance, per record. See
[federation and sovereignty](../about/federation-and-sovereignty.md) and
[who can see your data](who-can-see-your-data.md).

## Curated lists

Following a node pulls every shareable design it publishes. A curated list is
narrower: a named set of pinned versions. A later edit of a design does not
move the list. The publisher bumps the pin on purpose. The full how-to is
[Curated lists](curated-lists.md); this is the short version.

A node admin publishes one at **Lists** (`/lists`), or:

```bash
ohm federation lists publish --name "Field designs" --pin sha256:abc
```

An organisation's admin can publish a list for that organisation. A private or
members-only design is refused, so a list never widens who can see a record.

Subscribe from the same page, or:

```bash
ohm federation lists subscribe --peer https://peer.example --list field-designs
```

Sync then pulls those designs and nothing else from that node. A pin the
publisher adds arrives on the next sync. When they bump a pin, you keep both
versions and the old one is labelled superseded, with the hash that replaced
it. When they remove a pin, you keep the design, labelled removed from the
list. Nothing already stored is deleted because a list changed.
`ohm federation lists marks` reads those labels. Unsubscribing stops the pull
and leaves the designs you already have.

## Running it somewhere other than your laptop

Compose is the supported path everywhere, including on a server. A VM with Docker
installed runs the same four containers with the same command — put a reverse
proxy in front for TLS, set `API_KEYS`, and you have a node.

**On Azure**, there's a managed alternative: Container Apps with a provisioned
Redis, worker, and secrets, described in
[Deploy a node on Azure](deploy-a-node-on-azure.md). It is one option rather than
the blessed path — we maintain it because it's what the public instance runs.

**On AWS and Google Cloud**, S3 and Cloud Storage are supported as storage
backends today, and you configure them in `.env` like any other provider. There
is no equivalent managed-compute deployment for either; run Compose on an EC2
instance or Compute Engine VM. We'd rather say that plainly than imply a
cloud-agnostic deployment story we haven't built.

## What running your own actually involves

Being straight about the commitment, because "self-host it" is easy to say:

- **Storage** you administer and back up
- **Upgrades** on your schedule — nobody pushes them to you, which is the point,
  but it does mean nobody pushes them to you
- **Access control** — who holds credentials on your instance
- **Federation decisions** — which peers to follow, and what to share

Beyond the initial setup this is ordinary web-service operation, not a
specialism. A team that already runs containerised services will find nothing
exotic here.

!!! tip "Pin a version"

    Compose pins the image tag to a specific release, so an upgrade is something
    you choose. `OHM_VERSION=0.10 docker compose up` follows patch releases
    within a minor version instead.

## Beyond the basics

Self-hosting also comes with tooling that doesn't live in the web interface —
scripts and make targets for setup, bulk import, and validation, plus the
day-to-day work of administering a federated instance. Those are documented in
the project's developer documentation rather than here.

Developers changing OHM itself want `docker compose up --build`, which builds the
images from your working tree instead of pulling them.

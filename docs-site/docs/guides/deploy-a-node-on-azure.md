---
title: Deploy a node on Azure
area: selfhost
surface: selfhost
---

# Deploy a node on Azure

This stands up a **new** OHM environment on Azure Container Apps — your own
resource group, storage, API, and (when you want them) background-generation
workers. It does **not** change the public openhardwaremanager.org deployment;
that stack is separate.

!!! note "One option, not the default"

    Self-hosting does not require Azure or any cloud account.
    [Run your own node](run-your-own-node.md) is the supported path everywhere,
    including on a server you own — it's one `docker compose up`, and it's what
    to use unless you specifically want managed infrastructure.

    This guide exists because it's what the public instance runs, so it's the
    cloud path we can keep honest. There is no equivalent for AWS or Google
    Cloud; both are supported as *storage* backends, with compute via Compose on
    a VM.

You need the OHM source tree (the Terraform lives under
`deploy/terraform/azure/`), an Azure subscription you can create resources in,
and a published OHM container image.

## What gets created

| Piece | Role |
|-------|------|
| Resource group | Isolates the environment so you can tear it down cleanly |
| Storage account + container | Where designs, facilities, and packages live |
| File share | Where the node's own identity lives |
| Container Apps environment | Runs the API (and optional worker) |
| API Container App | The OHM service, with a random admin `API_KEYS` value |
| Redis + worker *(optional)* | Celery broker and background worker for async generate-from-url |
| Encryption secrets *(production)* | `OHM_ENCRYPTION_SALT` / `OHM_ENCRYPTION_PASSWORD` to encrypt members' signing keys and the LLM keys admins store in Settings |

## Prerequisites

- Azure CLI, logged in (`az login`) with permission to create resource groups,
  Container Apps, storage, and (if you enable jobs) Azure Cache for Redis
- [Terraform](https://developer.hashicorp.com/terraform/install) 1.5 or newer
- A pullable image, for example `touchthesun/openhardwaremanager:<version>` —
  pin an explicit version; don't track `latest` for anything you depend on

## Fastest path: one peer with jobs

The repository includes a minimal single-node example at
`deploy/terraform/azure/examples/single-peer/`. Copy that root (or the
`ohm_node` module usage from `deploy/terraform/azure/main.tf`) into a working
directory, then set at least:

```hcl
environment = "production"   # provisions LLM encryption secrets
enable_jobs = true           # Redis + Celery worker + JOBS_ENABLED on the API
image       = "touchthesun/openhardwaremanager:<version>"
```

Apply from that directory:

```bash
terraform init
terraform apply
```

The module outputs the API hostname (`fqdn`) and a sensitive admin API key.
Point a reverse proxy — or the frontend image's `API_UPSTREAM_URL` — at that
HTTPS origin.

If you run the website too, set the same `OHM_PROXY_SECRET` on it and on the API, so
that its visitors don't share one sign-in limit. See
[Security modes](security-modes.md#when-the-website-reaches-the-api-over-the-internet).

### What `enable_jobs` and `environment` do

| Setting | Effect |
|---------|--------|
| `enable_jobs = true` | Provisions Redis and a no-ingress worker app; sets `JOBS_ENABLED`, `JOB_BROKER_URL`, and `JOB_RESULT_BACKEND` on the API |
| `enable_jobs = false` | API only (default on the multi-peer federation lab, to control cost). Generate-from-url still works **synchronously**, but long runs can hit proxy timeouts |
| `environment = "production"` | Boots with real LLM encryption secrets so **Settings → LLM providers** can store keys |
| `environment = "test"` | Fine for short-lived labs; the app will refuse to persist LLM keys against development defaults |

Async import behaviour is described in
[Import from a URL](import-from-a-url.md).

## Multi-peer federation lab

If you need several regional peers to exercise federation (not a permanent
self-host), use the ephemeral lab under `deploy/terraform/azure/`:

```bash
cp deploy/terraform/azure/environments/federation-ephemeral.tfvars.example \
   deploy/terraform/azure/environments/federation-ephemeral.tfvars

# Optional: enable_jobs = true / environment = "production" in the tfvars
# when you want the same job stack on every peer (costs more).

./deploy/terraform/azure/scripts/up.sh
```

`up.sh` runs a two-pass apply so peer URLs can be wired into
`OHM_FEDERATION_MANUAL_PEERS`. Tear everything down with
`./deploy/terraform/azure/scripts/down.sh` when finished — destroy removes the
resource group; leftover cost should be ~zero after that completes.

Each node's own identity is on a file share in its storage account, and its members'
keys are with its records, so both survive a new revision. `down.sh` deletes the
resource group with all of it: **destroy loses them.**

## Identity keys

Members' signing keys are in the blob container with the records, encrypted with
`OHM_ENCRYPTION_SALT` and `OHM_ENCRYPTION_PASSWORD`. A copy of the records alone
can't be used to sign as anyone. **Back those two values up separately**: without
them the keys can't be read
([what happens then](upgrades-and-backups.md#members-signing-keys)).

The node's own identity, used for federation, is not encrypted. It is on the file
share, which the API mounts at `/app/storage/federation`.

!!! warning "Updating a node made before 0.18.2"

    Its keys may be only on the container's own disk, and updating replaces that
    container. In the Azure portal, open the container app, then **Monitoring →
    Console**, and run `ls /app/storage/federation`. If it lists `identity.json` or
    `identities`, **copy them out first**, then put them in the `ohm-identities`
    share. The node reads members' keys from there at its next start. If you do not,
    the node starts with a new identity, and each member gets a new one at their next
    sign-in.

To check a node, look at its log just after it starts. If its members' keys are
missing, it logs `… member(s) have no identity on this node`.

## After the first apply

1. Open `https://<fqdn>/health` and confirm the instance reports healthy storage.
2. Make yourself the first admin. On your own computer, with the
   [`ohm` command](use-the-cli.md) and the `API_KEYS` value from the output:

    ```bash
    OHM_API_KEY=<the API_KEYS value> \
      ohm --server-url https://<fqdn> identity setup-link create --admin
    ```

    It prints `/setup#...`. Put the address of the node's **web interface** in front,
    open it, and choose a username and password. This stack deploys only the API, so
    without a web interface, keep using the key (`Authorization: Bearer …`).
3. If you set `environment = "production"`, add an LLM provider under
   **Settings → LLM providers** (or keep using process env keys).
4. Choose who may use it, under **Who can use the language model** on the same
   page. The default is signed-in members. See
   [Configure an LLM](configure-an-llm.md#who-can-use-the-language-model).
5. If you set `enable_jobs = true`, run a generate-from-url import and confirm
   the UI shows a progress bar rather than hanging on a long request — see
   [Import from a URL](import-from-a-url.md).

Day-to-day self-host expectations (storage, upgrades, access control) are in
[Run your own node](run-your-own-node.md).

## What this path is not

- It is **not** the CD pipeline for the public OHM instance. That continues to
  use a separate deploy script against an existing resource group.
- Turning jobs on for that public stack requires the same Redis + worker
  wiring there; publishing a new API image alone does not enable background
  generation.

Operator detail (variable reference, CPU/memory pairs, idle cost policy) stays
in `deploy/terraform/azure/README.md` in the source tree.

---
title: Configure an LLM
area: llm
surface: selfhost
---

# Configure an LLM

OHM reads repositories and turns them into structured design records. Most of
that works without an LLM: it reads files, licences, versions and bills of
materials using direct extraction, pattern rules and language processing.

An LLM adds the part those cannot do — reading prose and saying *what the thing
is for*. It is **optional**, and OHM is designed to be honest about running
without one.

## Who can use the language model

Every run is paid for by whoever owns the provider account, so an admin decides who
may start one. Go to **Settings → LLM providers**. The choice is at the top of the
page.

| Setting | A visitor who is not signed in | A signed-in member or an admin |
|---|---|---|
| **Off** | Generates without it | Generates without it |
| **Signed-in members** (the default) | Is asked to sign in, or to generate without it | Uses it |
| **Everyone** | Uses it, up to the daily limit | Uses it, with no limit |

It takes effect on the next run, everywhere on the node, and it is stored with the
node's records, so it survives a restart or a new server. The same page says
whether a provider is connected: without one, nothing uses a language model
whatever you choose.

From the command line, with an admin key in `OHM_API_KEY`:

```bash
ohm llm access                                  # show it
ohm llm access --set members
ohm llm access --set everyone --daily-limit 20
```

Over the API it is `GET` and `PUT /v1/api/llm/access`. Anyone may read it; only an
admin may change it.

!!! warning "Everyone means strangers spend your money"

    You are asked to confirm this. The daily limit is **20 runs**
    unless you change it. All visitors share it, each repository counts as one run,
    and it starts again at midnight UTC. When it is used up, visitors are offered
    sign-in or a run without the language model. Runs differ in cost, so set a
    spending limit with your provider as well.

### Limits set on the server

Two environment variables take precedence over the setting. The page says so when
one of them does.

| Variable | Effect |
|---|---|
| `LLM_ENABLED=false` | Holds the setting at **Off**. See [turning it off](#turning-it-off-without-deleting-anything) |
| `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM=true` | Rules out **Everyone** |
| `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM=false` | Not a limit: the node starts at **Everyone**, until an admin chooses |

Leave the second one unset unless you want to rule out **Everyone** for good.

## Do you need one?

You do not need an LLM to use OHM. You will notice its absence in one specific
place.

Generating a design from a URL with no LLM configured produces a manifest with
most fields filled in, but leaves **`function`** empty — the one- or two-sentence
description of what the hardware does. `function` is required by OKH, so the
review screen asks you to write it before you can download the design or send it
to matching.

On a real project — the OpenFlexure Microscope — heuristic-only generation
filled in the title, version, documentation language, licensor and licence
correctly, and left exactly that one field for a human. If you are importing a
handful of designs, typing a sentence each time is fine. If you are importing
hundreds, an LLM is worth configuring.

## Three ways to configure one

### 1. In the web app (recommended)

**Settings → LLM providers.** Add a key for your provider; it is encrypted before
storage and never returned to the browser. Keys can be rotated or deleted from
the same screen, and take effect without restarting anything.

This is the option to use if you want your key stored with the node rather than
sitting in a shell profile or a deployment config.

### 2. An environment variable

Set the key your provider expects:

```bash
ANTHROPIC_API_KEY=sk-...        # or
OPENAI_API_KEY=sk-...           # or
AZURE_OPENAI_API_KEY=...
```

Convenient for local development, where a `.env` file is already how everything
else is configured.

### 3. A local model with ollama

No API key, no cloud provider, no per-request cost:

```bash
LLM_DEFAULT_PROVIDER=local
OLLAMA_BASE_URL=http://localhost:11434   # optional; this is the default
```

Ollama is **opt-in only**. Naming it as the provider, or setting its base URL,
is what enables it — OHM never assumes a local model is present just because
ollama's client would default to `localhost`. Otherwise every node would believe
it had a local model, and every generation would fail against nothing.

### The command line uses the same configuration

`ohm llm` commands read exactly what generation reads — including credentials
stored through **Settings**, which they previously could not see. So a key added
in the web app works on the command line too, without being repeated in the
environment.

## When several are configured

A stored credential wins over an environment variable for the same provider, so
rotating a key in **Settings** takes effect even if an old one is still in the
environment.

To choose between *different* providers, pick one in **Settings → LLM
providers**: each stored credential shows a **Make active** button, and the
active one is badged. The choice is recorded on the node, so it survives a
restart and means the same thing in every worker.

From the command line:

```bash
ohm llm providers set openai
```

An environment variable does the same for a node you configure by deployment
rather than through the app:

```bash
LLM_DEFAULT_PROVIDER=openai
```

Precedence, most specific first:

1. a provider named on the request itself
2. **the choice recorded in Settings** — someone made it deliberately, and more
   recently than the deployment was configured
3. `LLM_DEFAULT_PROVIDER`
4. otherwise, the preference order below

This ordering applies to *generation*, not only to the Settings screen. That is
worth stating because it did not always: generation read `LLM_DEFAULT_PROVIDER`
and never the recorded choice, so a node could show a provider as active and
still generate without an LLM.

An explicit choice is used **on its own**. If you name `openai` and no OpenAI
credential is configured, generation runs without an LLM rather than quietly
falling back to a different provider — being silently billed for a provider you
did not choose is worse than getting no LLM.

With no recorded choice and no variable set, OHM picks whichever provider is
configured. With more than
one, it uses a fixed preference order and **logs which it chose**, so the
decision is never invisible. Ollama is only ever considered here if you have set
its base URL, and it is tried last — a node with both a cloud key and a local
model keeps using the cloud one.

## Changing the model

The stored key is never shown again, so changing the model does not ask for it.

In **Settings → LLM providers** the **Model** field shows the model stored for
the selected provider. Edit it, leave **API key** blank, and choose **Save
model**. The key stays as it was, and whether the provider is the active one does
not change. To rotate the key as well, fill in both. The model field is
pre-filled, so saving a new key keeps the model you had.

From the command line:

```bash
ohm llm providers set anthropic --model <model-name>
```

This saves the model with the credential, then makes that provider active, as
`set` always does. It reads and writes the node's credential store directly, so
run it where it can reach that storage.

Over the API, an admin sends `PATCH /v1/api/llm/credentials/{provider}` with
`{"model": "<model-name>"}`. It answers `404` when nothing is stored for the
provider, and `409` when the stored key cannot be decrypted (save the key
again).

**Which processes see it.** The change is applied to the running service in the
process that handled the request. Other API workers, other replicas and the
Celery worker load stored credentials when they start, so they use the new model
after their next restart. The same is true of saving a key. If **Runtime** still
shows the old model after a hard reload, restart the node's processes.

A model name is saved as typed; nothing checks it at save time. For Anthropic,
the health check behind **Runtime** and the **Test** button sends a one-token
request with the configured model, so a name the provider rejects (a retired or
misspelled model, for instance) shows as unhealthy. Check one of them after a
change.

## Turning it off without deleting anything

```bash
LLM_ENABLED=false
```

To switch it off from the web app, choose **Off** under
[who can use the language model](#who-can-use-the-language-model). The variable
does the same from the server, and nobody can undo it from the web app.

It is a **kill switch, not an enable switch**. Configuring a provider is what
turns the LLM on; this turns it off regardless of what is stored — useful if
costs spike, or a provider is having an outage, and you want generation to keep
working in its degraded-but-functional form without destroying your credentials.

## Knowing whether it actually ran

The Generate page says before a run whether the language model will be used, and why
not. Afterwards, the result says what happened, and offers **Run again with the
language model** when a second run would use it.

Every generated design also carries this in its data. The quality report carries
`llm_used`, and when the answer is no, `llm_status` says why:

| Status | Meaning | What to do |
|---|---|---|
| `used` | the LLM contributed | — |
| `not_configured` | no provider is set up | add a credential |
| `disabled` | switched off, by the setting or by `LLM_ENABLED=false` | change [the setting](#who-can-use-the-language-model), or remove the variable |
| `needs_account` | the run was started without signing in, and this node keeps it for members | sign in and run again |
| `failed` | configured, but unreachable | check the key is valid and the provider is up |
| `skipped` | extraction was already confident enough | nothing; this is a success |
| `not_requested` | the request asked for no LLM | nothing |

A degraded run also says so in plain language on the review screen, so you are
never left wondering whether a thin manifest reflects a thin repository or a
missing provider.

`failed` and `not_configured` are deliberately distinct: one means your key is
wrong, the other means you have no key. Reporting them as the same thing would
send you to fix the wrong problem.

## Running in production

A node running with `ENVIRONMENT=production` — or any environment name other than
`development` or `test` — requires two values before it will start:

```bash
OHM_ENCRYPTION_SALT=...
OHM_ENCRYPTION_PASSWORD=...
```

These encrypt stored provider credentials. They are required **whether or not you
use an LLM**, because credential storage is initialised when configuration
loads. A node without them refuses to start rather than silently falling back to
default encryption keys.

Generate them as long random strings, keep them out of version control, and do
not change them once credentials are stored or members have joined. Stored LLM keys
and [members' signing keys](upgrades-and-backups.md#members-signing-keys) are
encrypted with them and cannot be recovered otherwise.

`LLM_ENCRYPTION_SALT` and `LLM_ENCRYPTION_PASSWORD` are the former names and
still work. They are deprecated because this encryption now protects more than
LLM credentials; set the `OHM_` names on new nodes. Do not set both to different
values.

### If those values do change

A credential is encrypted with them, but everything *about* it — the provider,
the model, the masked key, which provider is active — is stored in plain text
beside it. So a node that comes back with different encryption material still
lists the credential, and can still show it as active, while being unable to
decrypt the key itself.

**Settings marks such a credential `unreadable`** and offers no way to activate
it, because activating it cannot work. The fix is to save the key again in
**Settings → LLM providers**, which re-encrypts it under the current values.
Deleting it first is unnecessary; saving over it is enough.

Over the API, admin only:

```
PUT /v1/api/llm/credentials/anthropic
```

Saving a credential has no command-line equivalent: keys are written through
the app or the API, and `ohm llm providers` reads what they wrote.

## Asking a deployed node what it thinks

When Settings shows a provider as active and generated designs still say
"generated without an LLM", the two halves are reading different state. This
prints both, from inside the node:

```bash
python scripts/diagnose_llm.py
```

It reports the stored credentials, whether each one actually **decrypts**, and
the availability answer generation itself uses — so a disagreement names its own
cause rather than having to be inferred.

On Azure Container Apps, run it from your own terminal rather than the Cloud
Shell, which mangles long quoted commands:

```bash
az containerapp exec -n <app> -g <resource-group>
# then, at the container prompt:
python scripts/diagnose_llm.py
```

!!! warning "Omit `--command`"
    `az` 2.88 crashes with `IndexError: list index out of range` when
    `--command` arrives empty — which a wrapped line does. Its handler runs
    `startup_command[0]` on the value. The default is the string `sh`, so
    leaving the flag off skips that path entirely and drops you at a prompt.

**Run it in every container that generates.** With `JOBS_ENABLED=true`,
generation happens in the **Celery worker**, a separate container app with its
own environment — the API's answer does not describe it. A node whose API and
worker disagree is exactly the case this catches.

The script is read-only and prints no secret: keys appear masked, as they do in
Settings.

### What it cannot see

It runs in a **fresh process**, which is its blind spot. A fault that only
appears in a long-lived worker — stale cached state, a client bound to an event
loop that has since closed — cannot reproduce here, and the script will report a
healthy node while generation keeps failing.

The signature of that class is **the first job after a worker restart behaves
differently from the ones after it**. When you see that, stop asking the
container and read the worker's log during a real generation:

```
OKH generate-from-url: LLM preferred but unavailable (<reason>)
```

That line is emitted at the decision point, in the process that actually served
the job, and it names the reason. (One instance of this is fixed in the release following 0.12.1 — before it,
only the first generation after a worker start used the LLM. See the changelog.)

## Cost and quality notes

- Generation sends repository documentation to your provider. Do not point a
  shared or public node at a provider account you would mind seeing traffic on.
- OHM prefers a chunked strategy for large repositories, so a big project costs
  more than a small one.
- The LLM layer is one of several. If earlier extraction is already confident, it
  may be skipped entirely, and the report will say `skipped`.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Every design needs `function` typed in | No LLM configured — check the quality report's `llm_status` |
| Key added in Settings but nothing changed | Check [who can use it](#who-can-use-the-language-model) is not **Off**, and that `LLM_DEFAULT_PROVIDER` (if set) names the provider you added |
| Settings shows a credential as active while the runtime says no provider is available | The key was saved under different encryption material and is marked `unreadable`. Save it again |
| Settings shows a provider as active, but generated designs still say "generated without an LLM" | A stale `LLM_DEFAULT_PROVIDER` naming a provider you have no key for. An explicit choice is tried alone, so it does not fall back. Clear the variable, or make the same provider active in Settings |
| …and `LLM_DEFAULT_PROVIDER` is unset | With `JOBS_ENABLED=true` generation runs in the **Celery worker**, not the API. Ask that container: `python scripts/diagnose_llm.py`, and read its log during a real generation |
| The first generation after a worker restart uses the LLM, later ones do not | Fixed in the release following 0.12.1. Before it, each task closed the event loop its cached clients belonged to, so every job after the first read nothing and reported `not_configured` |
| Settings shows the new model, but **Runtime** still shows the old one, unhealthy | The process that answered has not loaded the change. A save or model change reaches the process that handled it at once; other workers, replicas and the Celery worker pick it up when they restart. Restart them, then reload the page (see [Changing the model](#changing-the-model)) |
| `llm_status: failed` | Key rejected, or provider unreachable. For ollama, check the base URL and that the model is pulled |
| Generation returns 401 | The node keeps its language model for members, or visitors have used up today's runs. Sign in, or pass `no_llm=true` |
| **Everyone** cannot be chosen | `GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM=true` is set on the server. Remove it and restart |
| The log says `Language model off: cannot read who may use it` | Storage is unreachable, or the stored setting is damaged. The node spends nothing until it can read it. Fix storage, or choose again |
| Node will not start in production | `OHM_ENCRYPTION_SALT` / `OHM_ENCRYPTION_PASSWORD` are missing |

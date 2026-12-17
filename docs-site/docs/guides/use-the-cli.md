---
title: Using the ohm CLI
description: What the ohm command-line tool is for, how it reaches a node, and the one thing to know before you use it on a node that needs a key.
area: selfhost
surface: cli
---

# Using the `ohm` CLI

`ohm` is the command-line tool for working with a node: managing records, running a
match, switching storage, checking health. It does what the web interface and the
[API](use-the-api.md) do, from a shell, which makes it the right tool for scripts and
for bulk work.

**On a node you've installed, set `OHM_API_KEY` first** ([Signing in](#signing-in)).
Without a key, a node that needs one refuses the CLI's writes.

## Run it

`install.sh` runs your node in containers and does not put `ohm` on your machine. To
get the command, use a clone of the repository:

```bash
git clone https://github.com/helpfulengineering/supply-graph-ai.git
cd supply-graph-ai
uv run ohm --help
```

The image also carries the CLI: `docker run <image> cli --help`. That starts a
**new** container, not your node. It has its own empty storage and nothing in it
knows about your running node, so it's for trying commands, not for managing the one
you have.

`ohm --help` may print a line about `CORS_ORIGINS` before anything else. It describes
a node setting and isn't an error.

## Point it at a node

By default the CLI talks to `http://localhost:8001`, which is where both install routes
put the API on the machine you set the node up on. For any other node:

```bash
uv run ohm --server-url https://node.example.org okh list-manifests
```

There's no environment variable for the server address, only the flag, so scripts
need to pass it each time. `--timeout` sets how long a request may take, in seconds.
`ohm config` shows what the CLI is currently using.

### Checking that a node is up

Use the node's own health endpoint, not the CLI:

```bash
curl -s http://localhost:8001/health
```

`ohm system health` and `ohm system ping` look like the right tools and aren't:

- **`ohm system health` reports on whatever it can reach.** With the node down, it
  falls back to checking itself in this process and prints `✅ System is healthy`,
  after a warning line that is easy to miss.
- **`ohm system ping` only tests that a TCP connection opens.** It takes the host
  from `--server-url` but the port from its own `--port` option, which defaults to
  `8001`, so it ignores the port in your URL. When it can't connect it prints an
  error and still exits `0`.

## Signing in

The CLI sends the key in the `OHM_API_KEY` environment variable, as a bearer token, with
every request it makes to the node's API. With no variable set it sends nothing.

```bash
export OHM_API_KEY=ohm_...
uv run ohm identity whoami           # prints the permissions behind that key
```

What the key changes depends on the node:

- **A node that needs a key for writes** (a node made by the installer does; see
  [when writes need a key](roles-and-permissions.md#when-writes-need-a-key)) refuses
  the CLI's writes without one:

  ```text
  API Error (401): Missing authentication token. Expected 'Authorization: Bearer <token>' header
  ```

  With `OHM_API_KEY` set to a key that may write, the same command succeeds. What the
  command may do is still decided by the key's [role](roles-and-permissions.md).
- **A Compose node left on its default** (`ENVIRONMENT=development`) accepts writes
  without a key, so the CLI works there with or without one. That's a property of an
  unsecured node. [Security modes](security-modes.md) explains the setting.
- **Without a key, reads** go through as an anonymous caller, so they show what an
  anonymous caller may see, not your private records.

Two commands don't work at all over HTTP at the moment, with or without a key:
`ohm okh set-compatible-manifests` and `ohm package download-zip` fail before they
reach the node. The commands that read the node's public health endpoint, such as
`ohm system health`, don't need a key.

## When the node isn't there

If the CLI can't reach the server, because the connection fails or times out, it
**does the work itself, in this process, against local storage**, and says so:

```text
Server unavailable, using direct service calls...
```

That's useful on the machine that holds the data, and it's easy to misread:

- It uses **the storage this shell's environment names**, which may not be your
  node's. A laptop with no node running reads the laptop's own empty storage and
  reports nothing found, which looks like a node that lost its data.
- It is **not filtered by who's asking.** The in-process path reads every record on
  that storage, private ones included. Treat what it prints as private.
- It only happens when the server can't be reached. If the server answers with an
  error, such as the `401` above, you get the error and no fallback.

If the warning surprises you, the server address is wrong. Check `--server-url`.

## What's in it

`ohm --help` lists the groups, and `ohm <group> --help` lists what's in each. They are
the reference, since the set changes with releases. In outline:

| Group | For |
|---|---|
| `okh` | Designs: create, validate, list, get, delete; generate from a URL; set visibility; provenance; import and export collections |
| `okw` | Facilities and workshops: the same, plus search and field-group disclosure |
| `match` | Match a design against facilities, the reverse (what can a facility make), match rules, export contacts |
| `package` | Build, verify, pin, push and pull packages |
| `storage` | Read or change a node's storage; `status` and `wipe` |
| `federation` | Follow peers, sync, and curated lists. See [Connect to other nodes](federation.md) |
| `identity` | Accounts, keys, invites, grants, the security policy, `whoami` |
| `asset` | Asset records for physical units, triage and repair |
| `llm` | LLM operations and providers |
| `system`, `utility`, `config` | Info, metrics, and the CLI's own settings. See [Checking that a node is up](#checking-that-a-node-is-up) before using `system health` or `ping` |
| `convert`, `taxonomy`, `file-types` | Format conversion, and the process and file-type taxonomies |

`ohm version` prints the version. There's no command for [asking workshops for a
quote](request-a-quote.md); that is in the web interface and the API.

## Output and scripting

`--json` prints JSON and `--table` prints a table. Give either before the command, and
most commands accept them after it too. A script should use `--json` and check the
exit code. Most commands exit non-zero when they fail, but not all do, as
`system ping` above shows, so check the output of anything you depend on. `-v` adds
diagnostic detail.

The same flags, `--use-llm`, `--llm-provider`, `--llm-model` and `--quality-level`,
turn on LLM help for the commands that support it. They need an LLM
[configured on the node](configure-an-llm.md).

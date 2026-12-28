---
title: Build a machine importer
area: okw
surface: api
---

# Build a machine importer

An importer reads machines from somewhere else, such as a spec sheet, a spreadsheet or
an inventory system, and registers them in OHM. OHM has none built in. It gives you a way
to check what you found before anything is saved.

If you only have a list to load once, you may not need one: put it in a file and use
[`ohm okw machine add --file`](register-your-machines.md#register-a-whole-workshop).

## How it works

1. Your importer reads the source and fills in what it finds.
2. It sends each machine to the **draft** endpoint, which saves nothing and says what
   would happen.
3. A person looks at the drafts and corrects them.
4. Your importer registers the machines they approved.

You need the facility's ID, and a [write key](get-a-write-key.md) for the account that
created the facility. No other account can change its machines.

## Check a machine

```bash
curl -X POST "$OHM/v1/api/okw/$FACILITY/machines/draft" \
  -H "Authorization: Bearer $OHM_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "manufacturing_process": "resin printing",
    "make": "Formlabs",
    "model": "Form 3L",
    "size": {"length": 335, "width": 200, "height": 300, "unit": "mm"},
    "source": {"kind": "import", "url": "https://example.org/form-3l"}
  }'
```

| In the answer | Meaning |
|---|---|
| `machine` | The machine as it would be stored, with sizes in mm |
| `errors` | Why registering it would be refused. The draft itself still answers 200 |
| `warnings` | It can be registered, but something is worth a look |
| `missing` | Useful fields that are still empty |
| `summary` | What it will match, in one sentence |
| `narrowed_processes` | Processes the facility declares that this machine would now answer for |

Show all of these to the person reviewing. `narrowed_processes` matters most: once a
machine answers for a process, its size and status decide, and the facility may match
fewer designs.

## What to send

A machine needs a `manufacturing_process`, and either a `name` or both `make` and
`model`. The rest is optional. Your node's `/v1/docs` lists every field with its unit.

**Processes.** Send any name the taxonomy knows. An unknown one is an error that suggests
close matches. `GET /v1/api/taxonomy` lists them all, and its `size_check` says which
sizes a process is compared on:

| `size_check` | Send |
|---|---|
| `box` | `size` with length, width and height |
| `sheet` | `size` with length and width |
| `turning` | `turning_capacity` (largest diameter) and `distance_between_centres` (longest part), in mm |
| `none` | No size |

**Sizes.** `size` is the largest *part* the machine takes, not the size of the machine
itself. Its unit is `mm`, `cm`, `m` or `in`. `bed_size`, `build_volume` and
`working_surface` are shown to people, and never compared with a part.

**Source.** Set `source.kind` to `import`, and `source.url` to the page the details came
from. OHM shows the address and never opens it.

## Two rules

**Do not guess.** Leave out what the source does not say. OHM lists it under `missing`,
and matches say the size is not verified. That is a true answer. A guessed size gives a
wrong one, and nobody will know to check it.

**Do not register without a person's approval.** A registered machine changes which
designs the facility matches straight away.

If you offer your importer as a service, answer in the shape of the draft response. Any
tool that can show a draft can then show yours.

## Register

Send 1 to 100 machines together. If one has an error, none is registered.

```bash
curl -X POST "$OHM/v1/api/okw/$FACILITY/machines" \
  -H "Authorization: Bearer $OHM_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"machines": [{"manufacturing_process": "CNC milling", "make": "Haas", "model": "Mini Mill", "count": 2}]}'
```

`count` registers that many identical machines, each with its own ID.

**Sending the same machine twice registers it twice.** Before you import again, read
`GET /v1/api/okw/{id}/machines?include_retired=true` and compare, for example by
`serial_number`, which only the facility's creator can see. To change a machine that is
already there, send `PATCH /v1/api/okw/{id}/machines/{machine_id}` with the fields that
changed.

**Someone may be editing at the same time.** Each machine and the facility have a
`revision`. Send the one you read as `expected_revision`, and OHM refuses the change if it
is out of date.

## When it is refused

| Status | Reason |
|---|---|
| 401 | No key, or one that is not valid |
| 403 | Another account created this facility |
| 404 | No such facility or machine, or this key may not see it |
| 412 | It changed since the revision you sent. Read it again |
| 422 | The machine cannot be registered as sent |

A 422 has two forms. For a machine that breaks a rule, `detail.errors` lists every problem
with its field, such as `machines[1].manufacturing_process`. For a request that does not
fit the format, such as an unknown field name or a negative size, `detail` is itself a
list, with the place of each problem in `loc`.

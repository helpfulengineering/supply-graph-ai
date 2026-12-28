---
title: Register your machines
area: okw
surface: cli
---

# Register your machines

List each machine in your workshop, what it does and how large a part it takes, and
keep its status up to date. Designs then match what your workshop can make today.

You need the account that created the facility, and the facility's ID
(`ohm okw list` shows it). Set up the command line first: see
[Use the CLI](use-the-cli.md).

## Register one machine

```bash
ohm okw machine add <facility-id> \
  --set manufacturing_process="resin printing" \
  --set make=Formlabs --set model="Form 3L" \
  --size 335x200x300mm
```

The command shows what the machine will match, and what is missing, then asks before it
registers anything:

```text
1. Formlabs Form 3L: Will match: Resin 3D Printing (SLA/DLP), parts up to 335 × 200 × 300 mm.
   not given: materials_worked
Register these machines? [y/N]:
```

A machine needs a **process**, and either a **name** or a **make and model**. Everything
else is optional, but give the size if you know it. Without one, the machine still
matches, and the match is marked *size not verified*.

`--size` is the largest part the machine takes: length × width × height, in `mm`, `cm`,
`m` or `in`. For a lathe, use `--set turning_capacity=250` (largest diameter) and
`--set distance_between_centres=750` (longest part) instead, both in mm.

## Register a whole workshop

Put the machines in a YAML or JSON file, up to 100 of them:

```yaml
- name: Form 3L by the window
  manufacturing_process: resin printing
  size: {length: 335, width: 200, height: 300}
- make: Haas
  model: Mini Mill
  manufacturing_process: CNC milling
  size: {length: 16, width: 12, height: 10, unit: in}
  count: 2
- name: Old laser
  manufacturing_process: laser cutting
  status: down
  expected_return: 2027-02-01
```

```bash
ohm okw machine add <facility-id> --file workshop.yaml
```

`count` registers several identical machines, each with its own entry. If one machine has
an error, none of them is registered. Fix the file and run the command again.

## Keep it up to date

`ohm okw machine list <facility-id>` shows your machines with their IDs.

| When | Run |
|---|---|
| A machine is being repaired | `ohm okw machine status <facility-id> <machine-id> down --expected-return 2027-02-01` |
| It works again | `ohm okw machine status <facility-id> <machine-id> operational` |
| It is broken, with no repair planned | `ohm okw machine status <facility-id> <machine-id> broken` |
| It was sold, scrapped or replaced | `ohm okw machine status <facility-id> <machine-id> retired --reason sold` |
| A new machine takes its place | `ohm okw machine replace <facility-id> <machine-id> --set name="New mill" --set manufacturing_process="CNC milling"` |
| A detail is wrong or missing | `ohm okw machine update <facility-id> <machine-id> --set make=Haas` |
| One entry stands for several machines | `ohm okw machine split <facility-id> <machine-id>` |
| You entered it by mistake | `ohm okw machine remove <facility-id> <machine-id>` |

Only an **operational** machine matches. The return date is for information: the machine
does not come back by itself on that day.

## Machines and the processes you declare

A facility can also declare a process without a machine, such as hand finishing. Once you
register a machine for a process, **your machines answer for it, and the declaration no
longer counts**. If that machine is down, or too small for a part, your workshop does not
match on that process. This includes broader names: a resin printer also answers for a
declared "3D printing". The command lists the processes this affects under
`narrowed_processes`.

When you remove or retire the last machine for a process, the declaration counts again,
and is listed under `leftover_declarations`. If you can no longer do that work, remove it:

```bash
ohm okw declared remove <facility-id> "Laser cutting"
```

## Who sees your machines

You choose that separately from who sees the facility, and serial numbers, owners,
locations and notes are only ever shown to you. See
[Who can see your data](who-can-see-your-data.md).

## From your own software

The commands use the public API, under `/api/okw/{id}/machines`. An importer needs two
calls:

1. `POST /api/okw/{id}/machines/draft` with one machine. It stores nothing, and returns
   the errors, the warnings and what is missing. Show that to a person.
2. `POST /api/okw/{id}/machines` with `{"machines": [...]}` once they agree. It registers
   all of them or none.

Set `source` to `{"kind": "import", "url": "..."}` so people can see where the details
came from. Misspelt fields are refused, not ignored. To avoid overwriting someone else's
change, send the `revision` you read back as `expected_revision`: if the record has
changed since, you get a `412` and nothing is saved.

Every field, with its unit, is in your node's API reference at `/v1/docs`. See
[Use the API](use-the-api.md).

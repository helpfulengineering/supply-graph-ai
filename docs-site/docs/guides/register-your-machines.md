---
title: Register your machines
area: okw
surface: web
---

# Register your machines

List each machine in your workshop, what it does and how large a part it takes, and
keep its status up to date. Designs then match what your workshop can make today.

Only the account that created the facility can do this. Anyone you let see your
machines can open the page, without the buttons.

## Register a machine

1. Open your facility and choose **Manage machines**, then **Register a machine**.
2. Say what it does. Pick the most specific process that is true.
3. Give it a **name**, or a **make and model**.
4. Give the largest part it takes, in mm or inches. The form asks for the sizes that
   matter for the process: a lathe has a diameter and a length, a laser cutter has no
   height.
5. Choose **Review**. You see what the machine will match and what is missing. Nothing
   is saved yet.
6. Choose **Register**.

Everything except the process and the name is optional, but give the size if you know it.
Without one, the machine still matches, and the match is marked *size not verified*.

Have several the same? Set **How many identical ones**. Each gets its own entry, so one
can be down while the others work. The page lists identical machines on one line; open
**Show each machine** to change one of them.

## Keep it up to date

| When | Choose |
|---|---|
| A machine is being repaired | **Change status** → Down, with a return date if you know it |
| It works again | **Change status** → Operational |
| It is broken, with no repair planned | **Change status** → Broken |
| It was sold or scrapped | **Change status** → Retired |
| A new machine takes its place | **Replace** |
| A detail is wrong or missing | **Edit** |
| One entry stands for several machines | **Split** |
| You entered it by mistake | **De-register** |

Only an **operational** machine matches. The return date is for information: the machine
does not come back by itself on that day.

Retired machines stay on record, hidden until you choose **Show retired machines**.
De-registering removes the entry for good.

## Machines and the processes you declare

A facility can also declare a process without a machine, such as hand finishing. Once you
register a machine for a process, **your machines answer for it, and the declaration no
longer counts**. If that machine is down, or too small for a part, your workshop does not
match on that process. This includes broader names: a resin printer also answers for a
declared "3D printing". The page tells you when this happens.

When you remove or retire the last machine for a process, the declaration counts again.
The page asks whether you can still do that work without the machine. If not, choose
**No**, and it is removed.

To check the result, open **What does matching see?** on the facility page.

## Who sees your machines

You choose that separately from who sees the facility, and serial numbers, owners,
locations and notes are only ever shown to you. See
[Who can see your data](who-can-see-your-data.md).

## From the command line

Set it up first: see [Use the CLI](use-the-cli.md). `ohm okw list` shows your
facility's ID.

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

`--size` is the largest part the machine takes: length × width × height, in `mm`, `cm`,
`m` or `in`. For a lathe, use `--set turning_capacity=250` (largest diameter) and
`--set distance_between_centres=750` (longest part) instead, both in mm.

### Register a whole workshop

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

### Change machines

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

The commands list the declared processes your machines now answer for under
`narrowed_processes`, and those left without a machine under `leftover_declarations`. To
remove one you can no longer do:

```bash
ohm okw declared remove <facility-id> "Laser cutting"
```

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

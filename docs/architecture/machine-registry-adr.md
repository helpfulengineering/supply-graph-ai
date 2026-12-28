# ADR: Machine registry

## Status

Accepted. Not yet implemented. The build is described in the
[technical spec](../design/machine-registry-spec.md) and the
[build plan](../design/machine-registry-build-plan.md).

## Date

2026-12-27

## Context

A facility's creator needs to register fabrication machines, record when they
break or are replaced, control who sees them, and have matching reflect all of
it. Terms used here (machine, capability, machine fit, machine status,
inventory visibility, machine draft) are defined in
[CONTEXT.md](../../CONTEXT.md).

What the code did when this was decided, checked by running it:

- Matching compared process names only. A 50 mm printer, a printer marked
  "Broken" and a closed facility all matched a design needing 305 mm.
- Names were compared loosely. FDM satisfied SLA, a lathe satisfied milling,
  and a vinyl cutter satisfied laser cutting.
- `ManufacturingFacility.from_dict` dropped a machine's sizes, so loading and
  saving a facility erased them.
- A machine had no ID and no status.
- The "Equipment" sharing group limited what peers received, not what this
  node's own API returned.

## Decision

1. **Machines stay inside the facility record**, in OKW's `equipment` list. One
   entry is one physical machine, with an ID and a status that OHM adds. Older
   entries with a `quantity` above one stay grouped until their owner splits
   them.
2. **Machines answer for their own process.** Where a facility has a machine
   that is not retired for a process, matching uses its machines and ignores
   the facility's declaration of that process. Declarations still count where
   there is no machine.
3. **Matching checks machine fit**: process, size and status. The outcomes are
   *fits*, *does not fit* and *unverified*. Unverified still matches, and says
   so.
4. **Machines are compared by the process taxonomy, not by similar names.**
   Declared capabilities keep the existing loose matching for now.
5. **Sizes use OKW's own fields**: X, Y and Z travel, and for lathes turning
   capacity and distance between centres. Values are decimal millimetres.
6. **One inventory visibility setting per facility**, using the existing four
   levels and never wider than the facility's own. It controls detail, not
   matching: a hidden machine still counts, with its details withheld. Serial
   number, owner, separate location and notes are for the creator only.
7. **Every input goes through a draft.** A draft endpoint checks a proposed
   machine and stores nothing. A person confirms it. The web form is the first
   client, and importers can follow using the published API.
8. **Only the facility's creator manages its machines**, through the existing
   ownership check.

## Considered options

- **Separate machine records.** Avoids rewriting the facility for each change
  and suits several editors, but matching, export, import and federation would
  each have to join two records, and stored facilities would stop being plain
  OKW.
- **One entry per model with a count.** Less typing, but it cannot say which
  machine is broken, and serial numbers, QR codes and replacements have nothing
  to attach to.
- **Adding machine and declared capabilities together**, as before. A broken
  machine's facility would keep matching through its declaration.
- **Treating unknown size as not fitting.** None of the 10 machines and none of
  the 62 designs in the development data states a size, so nearly every match
  would disappear.
- **Rejecting on a design's overall size.** That is the assembled size. A large
  assembly is often made of small parts.
- **Hiding a machine from matching as well as from view.** Owners would have to
  publish their inventory to be found, and results would differ by viewer.
- **Letting an organisation's affiliates manage machines.** An affiliation
  grants publishing on the organisation's behalf. Widening it would give new
  powers to everyone already affiliated.

## Consequences

- Registering machines makes a facility's results more accurate, which can mean
  fewer matches. A shop that registers one of its ten printers is judged on that
  one until the others are added. The UI says so.
- A facility that only declares FDM can still match an SLA design, while one
  with a registered FDM printer does not, until declared matching is tightened.
- On existing public facilities, anonymous visitors stop seeing the equipment
  list until the owner widens it.
- Repeated matching at different sizes can reveal roughly how large a hidden
  machine is. This is accepted and documented for owners.
- Two saves landing in the same instant in different worker processes can lose
  one, because storage has no conditional write. This is acceptable with one
  editor per facility, and must be solved before several people can edit one.
- A synced facility is copied once and never updated
  ([Federation MVP ADR](federation-mvp-adr.md)), so a peer's machine status goes
  stale. It is labelled with its date. Sync updates should land before
  federation is relied on for shared machines.
- Machine ID, name, status, and source are not OKW fields. Other OKW tools may
  ignore them.
- The OKW schema gives sizes as decimals and states no unit. Millimetres are
  OHM's convention.

## Related

- [Process taxonomy ADR](process-taxonomy-adr.md)
- [`members` visibility ADR](members-visibility-adr.md)
- [Organisation attribution ADR](organisation-attribution-adr.md)
- [OKW schema](https://map.internetofproduction.org/OKW_ERD), the published
  field list this was checked against

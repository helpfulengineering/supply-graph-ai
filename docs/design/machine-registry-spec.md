# Machine registry: technical spec

For the agents and developers building it. The reasons are in the
[ADR](../architecture/machine-registry-adr.md), the terms in
[CONTEXT.md](../../CONTEXT.md), and the order of work in the
[build plan](machine-registry-build-plan.md).

Items marked **[derived]** were not decided explicitly. They follow from a
decision, or fill a gap, and can be challenged in review.

## 1. Data model

### 1.1 `Equipment` (`src/core/models/okw.py`)

New fields, all optional so existing records stay valid:

| Field | Type | Notes |
|---|---|---|
| `id` | UUID string | OHM addition. See 1.3. |
| `name` | string | OHM addition, e.g. "Form 3 by the window". |
| `status` | `MachineStatus` | OHM addition. Absent means operational. |
| `status_changed_at` | datetime | Set by the server on each status change. |
| `expected_return` | date | Only with `down`. Informational: it never changes the status. |
| `retired_reason` | `replaced`, `sold`, `scrapped`, `other` | Only with `retired`. |
| `replaced_by` | machine ID | Only with `retired`. Must name a machine in the same facility. |
| `source` | `{kind, url?}` | How it was entered. `kind` is `manual`, `api` or `import`. The URL is stored and shown, and the server never fetches it. |
| `turning_capacity` | decimal mm | OKW field (swing). |
| `distance_between_centres` | decimal mm | OKW field. |

`MachineStatus` values: `operational`, `down`, `broken`, `retired`. Any status
may change to any other. Leaving `down` clears `expected_return`. Leaving
`retired` clears `retired_reason` and `replaced_by`.

`x_travel`, `y_travel`, `z_travel`, `bed_size`, `build_volume`,
`working_surface`, `laser_power` and `nozzle_size` become decimals, as in the
OKW schema. Whole values serialise as integers (`305`, not `305.0`), and absent
fields are omitted, so content hashes do not change for records that do not use
the new fields.

`condition` never affects status or matching.

### 1.2 Lossless load and save

`from_dict(to_dict(x))` must equal `x` for every field of
`ManufacturingFacility`, `Equipment`, `Agent`, `Location` and `Material`. Today
it loses, among others:

- on `Equipment`: `axes`, `bed_size`, `build_volume`, `computer_controlled`,
  `extraction_system`, `laser_power`, `nozzle_size`, `working_surface`, all three
  travels, `owner`, `tolerance_class`, `usage_levels`, `current_firmware`,
  `uninterrupted_power_supply`, and `additional_properties`;
- on the facility: `partners_funders`, `customer_reviews`, `record_data`;
- on `Agent`: `images` and `location`, and `contact` for affiliations.

Unknown keys on an equipment entry load into `additional_properties`. So does a
value that a known field cannot hold, such as `status: "needs love"`, because
older records may use these names for something else. The entry still loads, and
the value is saved back unchanged until the field is set.

### 1.3 Machine identity

An entry without an `id` gets a predictable one on load: UUIDv5 over the
facility ID, the entry's canonical JSON, and its position among identical
entries. The next save of that facility, for any reason, writes it. There is no
migration job.

An entry with `quantity` above one is a group. It has one ID and one status.
Splitting it creates `quantity` entries with new IDs, copies every field except
`serial_number`, and sets no quantity.

### 1.4 Facility updates

`PUT /api/okw/{id}` currently erases every field its request model has no slot
for, and the web form never sends owner, affiliations or coordinates.

- A field that is **absent** from the request keeps its stored value. Use
  Pydantic's `model_fields_set`, so an explicit `null` or `[]` still clears.
- `equipment` follows the same rule. If sent, it replaces the list as today, and
  entries are matched to stored machines by `id`.
- `location` is merged by key, so an edited city does not erase coordinates.
- An optional `expected_revision` is refused with 412 when it does not match.

The web form's flat `contact` (`email`, `phone`, `url`) does not match what
`from_dict` reads (`contact.contact.email`, `website`), so what the user types is
lost. The form must send the OKW shape, and the loader must read the flat shape
too, for clients that already send it.

`POST /api/okw/upload` stores a facility without its creator, so nobody can edit
it afterwards. It must stamp attribution as `/create` does.

## 2. Taxonomy (`src/config/taxonomy/processes.yaml`)

The generated Python fallback is refreshed with the project's script.
`make taxonomy-check` enforces that.

- Add `3d_printing_resin` under `3d_printing`. `3d_printing_sla` and
  `3d_printing_dlp` move under it. Aliases: resin, resin printing, resin 3d
  printing, msla, lcd printing, vat photopolymerization, vat
  photopolymerisation.
- Add `carpentry` (alias: woodworking) with children `carpentry_joinery`,
  `carpentry_inlay`, `carpentry_wood_turning`, `carpentry_wood_carving` and
  `carpentry_wood_finishing`. Each takes "Carpentry: X" as an alias.
  "Woodturning" moves here from CNC turning. Plain "finishing" stays with
  `surface_finishing`.
- Add an optional `size_check` per process, inherited from its parent:

| `size_check` | Processes |
|---|---|
| `box` | `3d_printing`, `cnc_machining` |
| `turning` | `cnc_turning` |
| `sheet` | `laser_cutting`, `plasma_cutting`, `water_jet_cutting`, `vinyl_cutting` |
| `none` (default) | everything else |

`GET /api/taxonomy` returns `size_check`, so forms know which size fields to
show. `ProcessTaxonomyPicker` must show three levels.

## 3. What a facility can do

A new pure module, `src/core/matching/facility_offer.py`, is the only place that
combines machines and declarations.

```python
@dataclass(frozen=True)
class FacilityOffer:
    machines: tuple[Equipment, ...]   # operational, process in the taxonomy
    declared: tuple[str, ...]         # declarations no machine answers for
    loose: tuple[str, ...]            # operational machines whose process is unknown

def facility_offer(facility: ManufacturingFacility) -> FacilityOffer: ...
def effective_processes(facility: ManufacturingFacility) -> list[str]: ...
```

- Every machine that is not retired **answers for** its process and that
  process's ancestors **[derived]**. Ancestors matter: with a broken SLA printer
  and a declared "3D printing", the loose matcher would otherwise still match a
  resin design. A machine does not answer for more specific processes.
- `declared` is `manufacturing_processes` minus every process answered for.
- `loose` keeps older entries working when their process is not in the taxonomy.
  They are compared as declarations are.
- `effective_processes` is what the facility can do now, as canonical IDs. For
  each working machine it includes the broader processes too **[derived]**: the
  map's process filter needs an exact ID, so a facility that registers an FDM
  printer would otherwise drop out of "3D printing".

`effective_processes` replaces `manufacturing_processes` wherever the question is
"what can this place do": network spaces and their process filter, the
coordinator's view, the Maps of Making document, and the match pre-filter. The
facility response keeps `manufacturing_processes` (declared) and adds
`effective_processes`.

Two derived lists tell clients about the ADR's side effects:

- `narrowed_processes`, after registering: declarations a machine now answers for.
- `leftover_declarations`, after retiring or de-registering: declarations that
  count again because no machine answers for them.

## 4. Machine fit

A new pure module, `src/core/matching/machine_fit.py`. No I/O and no service state.

### 4.1 Process

| Machine's process compared with the requirement | Result |
|---|---|
| Same, or more specific | Go on to size |
| More general | Unverified at best |
| Neither, but a capability rule allows it | Go on to size, and cite the rule |
| Neither | Does not fit |

If the requirement's own process is not in the taxonomy, machines are compared
with the existing layers, and the result is unverified at best **[derived]**.

### 4.2 Required size

In order, the first that exists:

1. The part's `outer_dimensions`, for requirements that come from a part.
2. `outer_dimensions` or `dimensions` in a process requirement's `parameters`.
3. The request's `largest_part`.

`manufacturing_specs.outer_dimensions` is the assembled size and is never used.

A design often lists the same process both with a size (on a part) and without
one (in `manufacturing_processes`). The entry without a size takes every size
stated for that process or a more specific one, and each must be met by some
machine **[derived]**. A part without a size does not take another part's size
**[derived]**.

Accepted keys: `length`, `width`, `height`, `depth`, `thickness`, `x`, `y`, `z`,
`diameter`, `unit`. Units: `mm` (default), `cm`, `m`, `in`. An unknown unit or a
value that is not a positive number means no size is known. So do a `units` key
and more than three lengths **[derived]**. Nothing is guessed.

### 4.3 Comparison

Compare in millimetres, allowing only for floating-point error (1e-6 mm).

- **Box:** try all right-angle orientations against X, Y and Z travel.
- **Sheet:** compare the part's two largest dimensions with X and Y travel. The
  result can be *fits*, with `unchecked: ["thickness"]`.
- **Turning:** the longest dimension against distance between centres, and the
  diameter against turning capacity. Without a stated diameter, use the diagonal
  of the other two dimensions **[derived]**.
- **None:** no size check and no flag.

Missing values never reject:

> Treat every missing dimension as unlimited for the machine and as zero for the
> part. If the part still cannot fit: **does not fit**. Otherwise, if anything
> was missing: **unverified**. Otherwise: **fits**.

`bed_size`, `build_volume` and `working_surface` are never compared.

### 4.4 Result

```python
@dataclass(frozen=True)
class MachineFit:
    outcome: Literal["fits", "unverified", "does_not_fit"]
    machine_id: str | None
    machine_name: str | None
    unchecked: tuple[str, ...]
    size_source: Literal["design", "request"] | None
    rule_id: str | None
    reason: str
```

## 5. Matching service

Four places in `matching_service.py` repeated the same layer loop
(`_can_satisfy_requirements`, `_can_satisfy_requirements_with_details`,
`_covered_requirement_indices`, `_generate_supply_tree`). They are replaced by
one `_evaluate_requirement(requirement, offer)`:

1. Try the machines. *Fits* wins, then *unverified*.
2. If neither, run today's layers over `declared` and `loose`.
   A process checked by size is then *unverified* when the size is known, because
   nothing says how large a part the facility takes **[derived]**.
3. If nothing matches, the requirement is not met.

It must cover single-facility, composite, nested and reverse matching, the CLI,
and the explanation. Cooking keeps its current path.

A facility marked `Closed` never matches. One in temporary closure does.

- `_generate_supply_tree` scores from the offer, not from the raw equipment and
  declared lists. An unverified fit keeps its score, and ranks below a verified
  one when scores are equal **[derived]**.
- `SupplyTree.from_facility_and_manifest` fills `capabilities_used` from
  `effective_processes`, so broken machines are not listed.
- **The 60% rule stays.** A facility that meets 60% of requirements still
  matches, even if a machine does not fit one of the others. The unmet
  requirement must be visible in the explanation. Today
  `_can_satisfy_requirements_with_details` stops at the first failure, so it must
  evaluate them all.
- **Pre-filter.** `_prefilter_facilities_by_required_processes` reads a
  `capabilities` key that facilities do not have. It always falls back to the
  first 200 candidates, so facility 201 can never match. Read
  `effective_processes` and order the pool by overlap. Facilities without overlap
  go last instead of being removed, so pools under the cap give the same results
  as before **[derived]**. Closed facilities are left out, so they take no place.

### 5.1 Request

`MatchRequest`, the file-upload match route and `ohm match` accept:

```json
{"largest_part": {"length": 12, "width": 12, "height": null, "unit": "in"}}
```

At least two dimensions are required. It applies to that run only. The CLI form
is `--largest-part 12x12in` or `305x305x100mm`. Reverse matching does not take it.

### 5.2 Response

Each solution gains, whether or not an explanation was requested:

| Field | Meaning |
|---|---|
| `machine_fit` | `verified`, `unverified`, or `not_applicable`: the weakest result among met requirements |
| `status_as_of` | Date, only for a synced facility whose machines were used |

`RequirementMatchDetail` gains `machine_fit`, a serialised `MachineFit`. If the
viewer may not see the inventory, `machine_id` and `machine_name` are null,
`unchecked` is empty, and the reason is one of three fixed sentences:

- "A machine at this facility fits. Its details are not shared."
- "A machine at this facility may fit. Its size could not be verified."
- "No machine at this facility fits."

Build explanations from the full facility, then redact. They are currently built
from the response's facility dict, which will already be redacted.

## 6. Inventory visibility

### 6.1 Storage

`DisclosureProfile` gains `inventory_visibility: VisibilityLevel | None`. No new
store. `PUT /{id}/disclosure` must keep it when the body does not mention it.

### 6.2 Effective level

```
unset, and "equipment" is ticked for the audience of the
facility's current visibility  -> the facility's visibility
unset otherwise                -> members
set                            -> the stored value
result = the narrower of that and the facility's visibility
```

"Current audience" follows `project_for_visibility`: a public facility uses the
public groups, a followers facility the followers groups. A facility with no
stored visibility resolves to `followers`, as today.

Once a value is set, the `equipment` disclosure group is ignored. It stays in the
enum so stored profiles still load, and the web checkbox is removed.

### 6.3 Enforcement

One function decides, using the existing `visible_to` rules:

```python
def visible_equipment(facility, level, viewer, *, owned) -> dict: ...
```

It returns the two response fields, `equipment` and `inventory_hidden`. Routes call
it through `OKWService.visible_inventories`, which finds the level and the owner for
many facilities at once.

- The creator sees everything.
- Someone the level admits sees an **allowlist** of fields. `serial_number`,
  `owner`, `location`, `notes`, and everything in `additional_properties` are
  left out.
- Anyone else gets an empty list and `inventory_hidden: true`.

It must cover:

- `GET /api/okw/{id}`, `GET /api/okw`, `GET /api/okw/search`;
- the new machine routes;
- every facility embedded in a match result, including composite
  `facility_details`, and in saved solutions;
- supply-tree metadata: `equipment_count` is dropped, and `capabilities_used` names
  each process once, so neither gives the number of machines;
- the federation projection.

Facilities supplied by the caller in a match request are not redacted.
Break-glass access is unchanged: it is audited and returns the full record.

A new test, `tests/parity/test_inventory_visibility_ratchet.py`, fails when a
route serialises a stored facility's equipment without this function. Like the
viewer-scope ratchet, it must include a case that proves it can fail.

### 6.4 Federation

`project_facility` includes `equipment`, reduced to the allowlist, only when the
effective level is `followers` or `public`. When machines are withheld,
`manufacturing_processes` carries `effective_processes`, still subject to the
operations group, so a peer does not match a broken machine's process.

On ingest, `RecordProvenance` gains `synced_at`, taken from the signed catalogue
record's `updated_at`. It stays out of `signing_payload`, and is omitted from
dumps when absent, as `signed_at` is.

## 7. API

A new module, `src/core/api/routes/okw_machines.py`, mounted under the existing
`okw` tag. Reads use `get_viewer` and `can_read`, and return 404 for a facility
the caller may not read. Writes and drafts use `require_write` and
`require_ownership`. Response models are declared, per
[API response contracts](../architecture/api-response-contracts.md).

| Method and path (under `/api/okw/{id}`) | Purpose |
|---|---|
| `GET /machines` | List. `include_retired=false` by default. |
| `GET /machines/{machine_id}` | One machine. |
| `POST /machines/draft` | Check a proposed machine. Stores nothing. |
| `POST /machines` | Register 1 to 100. All or nothing. |
| `PATCH /machines/{machine_id}` | Change details. |
| `PUT /machines/{machine_id}/status` | Change status. |
| `POST /machines/{machine_id}/replace` | Register a new machine and retire this one, in one save. |
| `POST /machines/{machine_id}/split` | Split a group. |
| `DELETE /machines/{machine_id}` | De-register. |
| `POST /declared-processes/remove` | Remove leftover declarations. |
| `GET`, `PUT /inventory-visibility` | Read or set the level. |

Register these before `GET /{id}` can shadow any of them, and check with a test.
`POST /machines/draft` is in `READS_EXPRESSED_AS_POST` only if the auth ratchet
requires a row. It is authorised as a write.

### 7.1 Input

```json
{
  "name": "Form 3L by the window",
  "manufacturing_process": "resin printing",
  "equipment_type": null,
  "make": "Formlabs",
  "model": "Form 3L",
  "size": {"length": 335, "width": 200, "height": 300, "unit": "mm"},
  "materials_worked": [{"material_type": "resin"}],
  "source": {"kind": "manual", "url": "https://example.org/spec"},
  "count": 1
}
```

- Any other `Equipment` field is accepted under its OKW name, except `quantity`:
  use `count`. Unknown keys are
  refused with 422, so a misspelt size is not silently stored.
- `size` is converted to millimetres and stored in the travel fields. For
  turning, use `turning_capacity` and `distance_between_centres`.
- `count` (1 to 50) creates that many entries. The total per call stays within
  100. A serial number with a `count` above one is refused.
- `equipment_type` defaults to the process, since OKW requires it **[derived]**.

Required: a process in the taxonomy, and either `name`, or `make` and `model`.
An unknown process is refused with up to five suggestions. A missing size is a
warning.

### 7.2 Draft response

```json
{
  "machine": {"manufacturing_process": "3d_printing_resin", "x_travel": 335},
  "errors": [{"field": "name", "message": "..."}],
  "warnings": [{"field": "size", "message": "..."}],
  "missing": ["materials_worked"],
  "summary": "Will match: Resin 3D printing, parts up to 335 × 200 × 300 mm.",
  "narrowed_processes": ["3d_printing"]
}
```

A draft with errors returns 200. Registering the same input returns 422 with the
same errors, from the same checking function. An importer returns this shape and
lists what it could not find in `missing`. It never guesses and never registers.

### 7.3 Changes and conflicts

- Every write loads the stored record, changes only what was asked, and saves
  through one service method. `ohm_*` keys and unrelated fields survive.
- Machines are returned as `{"machine": {...}, "revision": "..."}`. For the
  creator, `revision` is a hash of the stored entry; for others it is null. The facility carries one too. Neither is shown to anyone else, because a
  hash of hidden values can be tested against guesses.
- Machine writes accept `expected_revision`, and return 412 if it does not match.
  The web app always sends it. It is optional for scripts.
- A per-facility `asyncio` lock covers one process. It must not outlive its event
  loop: see "Process-scoped state" in `CLAUDE.md`. Two workers can still
  collide, which the ADR accepts.
- Write responses return the machine or machines, plus `narrowed_processes` or
  `leftover_declarations`.
- Retired machines stay in the record. De-registering a machine that another
  names in `replaced_by` clears that link.

## 8. CLI

`ohm okw machine` with `list`, `show`, `draft`, `add`, `update`, `status`,
`replace`, `split` and `remove`, plus `ohm okw inventory-visibility show|set` and
`ohm okw declared remove`. `add --file` takes JSON or YAML, one machine or a
list, and prints the draft and asks before registering unless `--yes` is given.

## 9. Web app

- **`/facilities/{id}/machines`:** list, status changes, edit, replace, split,
  de-register. Identical machines are grouped for display. Retired ones are
  behind a toggle. Everyone may open it, and only the creator sees controls.
- **Register:** form, then review (the draft response), then register. Size
  fields follow the process's `size_check`. Units can be mm or inches.
- **Questions to ask:** after the first machine for a process, explain
  `narrowed_processes`. After the last one goes, ask "Can you still do this
  without it?" for `leftover_declarations`, and remove them if not.
- **Facility form:** the equipment section goes, replaced by a link.
- **Sharing panel:** "Machine inventory visible to" replaces the Equipment
  checkbox. The creator sees a one-time note about the changed default.
- **Facility page:** hidden inventories say so. "What does matching see?" reads
  `effective_processes`, because extracting from a redacted record would
  understate it.
- **Match:** an optional "Largest part" input, and a label on each result:
  verified, "Size not verified", or nothing when size does not apply. Synced
  results show "Machine status as of {date}".

## 10. Tests that must exist

Each must be seen to fail without the change it covers.

| Area | Cases |
|---|---|
| Load and save | Round trip of a facility with every field set. An edit through the web form's payload keeps owner, coordinates and machines. |
| Fit | 12 in fits 305 mm and not 300 mm. A rotated part. Two dimensions only. A missing machine axis. A 50 mm bed is refused. An unknown unit is unverified. Sheet thickness is reported. A large assembled size does not reject. |
| Process | SLA design: SLA fits, FDM does not, generic 3D printer is unverified. "Resin" design: FDM does not fit. Lathe refused for milling. |
| Status | Down, broken and retired do not match. No status matches. |
| Precedence | Broken SLA plus declared SLA, and plus declared 3D printing: no match. Retiring it: matches again and is reported. A declared-only facility gives the same results as before. |
| Visibility | Every level against anonymous, member and creator, on every route in 6.3. A hidden machine matches without its name, size or count in the response. The serial number appears for the creator only. |
| API | Not the creator: 403. Unreadable facility: 404. Out-of-date revision: 412. One bad machine in a batch: nothing saved. Draft stores nothing. |
| Pool | The only suitable facility at position 201 is found. |
| End to end | Register a resin machine of 305 × 305 mm, and a design that needs 12 × 12 in resin parts matches it. Mark it broken, and it does not. |

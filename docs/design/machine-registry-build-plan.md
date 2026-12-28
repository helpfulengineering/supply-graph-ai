# Machine registry: build plan

Target release: **0.18.0**. Read the
[ADR](../architecture/machine-registry-adr.md) and the
[technical spec](machine-registry-spec.md) first. Section numbers below refer to
the spec.

## How to work

- Slice 1 fixes existing bugs and goes to `main` by itself. It can ship as a
  patch release.
- Slices 2 to 9 are pull requests into `feat/machine-registry`, in order, each
  branched from the updated feature branch. Do not stack them. Merge `main` in
  after slice 1 lands, and again before the final merge.
- A slice is done when `make ready` passes, plus `npm run frontend-ready` if it
  touches `frontend/`. A new endpoint, its CLI command and its docs land in the
  same slice.
- An endpoint the web app does not call yet needs a row in
  `tests/parity/manifest.py`. The slice that adds the call deletes the row.
- Each slice adds a changelog fragment in `changelog.d/`.
- Write the failing test first. For matching, record the results before and after
  using the existing match harness (`make match-harness`).

## Slices

### 1. Stop facilities losing data

Spec 1.2, and 1.4 without `expected_revision`. No new features.

- Make loading and saving lossless. Preserve fields a `PUT` does not mention.
- Keep contact details entered in the web form.
- Stamp the creator on `POST /api/okw/upload`.

Done when a facility with every field set survives a load, a save, and an edit
from the web form. Data already erased cannot be recovered. The changelog should
say so.

### 2. Taxonomy

Spec 2. Depends on nothing after slice 1.

- Resin and carpentry processes, `size_check`, and the three-level picker.
- Compare declared-capability match results before and after, and put the
  differences in the pull request.

Done when "Resin printing" no longer resolves to plain 3D printing.

### 3. Machine model and facility offer

Spec 1.1, 1.3 and 3.

- New fields, statuses, predictable IDs, and `facility_offer`.
- Use `effective_processes` in network spaces, the coordinator view and the Maps
  of Making document.

Done when a process that comes only from a machine appears on the map, and
disappears when that machine is broken.

### 4. Inventory visibility

Spec 6. Comes before the machine API, so no machine is ever served unprotected.

- The setting, its default, the single enforcement function on every listed
  route, the federation projection, and the ratchet test.
- `GET`/`PUT /inventory-visibility` and the CLI command.
- Update `docs-site/docs/guides/who-can-see-your-data.md`, including that sizes
  can be guessed through matching.
- A changelog entry for the changed default on public facilities.

Done when no route returns a serial number to anyone but the creator.

### 5. Machine API and CLI

Spec 7 and 8, and `expected_revision` from 1.4.

Done when a whole shop can be registered from one file, and the published API
description is enough to write an importer without reading our code.

### 6. Machine fit in matching

Spec 4 and 5. The highest-risk slice, because it touches every matching path.

Do it in this order, as separate commits:

1. Replace the four loops with `_evaluate_requirement`, with **no change in
   results**.
2. Add machine fit, the precedence rule and the explanations.
3. Add `largest_part` to the API and CLI.
4. Fix the pre-filter.

Done when the end-to-end case in spec 10 passes, and facilities without machines
give the same results as before.

### 7. Web: machines

Spec 9, first five points. Needs slices 4 and 5.

Done when the creator can register, review, change the status of, replace, split
and de-register a machine without the CLI.

### 8. Web: matching

Spec 9, last two points. Needs slice 6.

Done when the 12 × 12 inch resin example works entirely in the browser.

### 9. Synced machines and release

- `synced_at`, and the "as of" labels (spec 5.2 and 6.4).
- A user guide for registering machines, and an importer guide for the draft
  contract.
- **Before the merge to `main`:** get the Security job passing. It fails on
  published advisories for `pillow` and `pypdf`
  ([#707](https://github.com/helpfulengineering/supply-graph-ai/issues/707)).
  Pull requests into the feature branch skip that scan, so they will not show it.
- Remove `feat/machine-registry` from the branch list in `ci-cd.yml`.
- Merge to `main`, then follow the [release steps](../RELEASE.md) for 0.18.0.
  Publishing does not deploy.

## Risks

| Risk | What limits it |
|---|---|
| The matching refactor changes results unnoticed | Refactor first with no change, then compare against recorded results |
| A route leaks machine details | One enforcement function, a ratchet test, and slice 4 before slice 5 |
| Owners are surprised by fewer matches | The UI explains it when they add a machine |
| Few results are size-verified at first | Expected: no design in the development data states a part size. "Largest part" covers it until designs do |

## To confirm

1. **Is federation switched on at any node?** If so, slice 4 changes what those
   peers receive, and the sync follow-up becomes more urgent.
2. **Units.** The OKW schema states none. The full specification could not be
   read, because the site refuses automated requests.
3. **The 60% rule.** A design that needs five processes can still match a
   facility whose machine is too small for one of them. The plan keeps the rule
   and shows the unmet requirement.
4. **Closed facilities still match.** A facility marked `Closed` matches like an
   open one unless the caller filters by status. The plan leaves this alone.
5. **Items marked [derived] in the spec.**

## Follow-up issues

Filed on GitHub. Each keeps its open questions, which need answers before work
starts.

1. **Let several people manage a facility.** ([#708](https://github.com/helpfulengineering/supply-graph-ai/issues/708)) Only its creator can today. *Open:*
   named co-admins, organisation roles, or both? Who can remove whom? Does it
   cover sharing settings? Needs a storage write that fails if the record changed.
2. **Match declared capabilities by the taxonomy.** ([#709](https://github.com/helpfulengineering/supply-graph-ai/issues/709)) Similar names currently count,
   so a vinyl cutter satisfies laser cutting. *Open:* how much do results change on
   a real node? Does it apply to Maps of Making entries?
3. **State part sizes on designs.** ([#710](https://github.com/helpfulengineering/supply-graph-ai/issues/710)) A part editor in the web app, and size
   extraction during design generation. *Open:* one feature or two? How is an
   extracted size confirmed?
4. **Update synced facilities when the original changes.** ([#711](https://github.com/helpfulengineering/supply-graph-ai/issues/711)) Copies are never
   updated today. *Open:* what happens to local edits, to withdrawn facilities, and
   does it also cover designs? Should land before peers rely on shared machines.
5. **Review the process taxonomy.** ([#712](https://github.com/helpfulengineering/supply-graph-ai/issues/712)) *Open:* scope, who maintains it, whether to
   adopt an outside vocabulary, and how renamed processes affect stored records.

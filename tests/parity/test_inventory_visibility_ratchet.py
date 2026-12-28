"""A route that returns a stored facility must not decide alone who sees its machines.

``visible_equipment`` decides (docs/design/machine-registry-spec.md, 6.3), and
routes reach it through ``OKWService.visible_inventories``. A handler that reads
``facility.equipment``, or dumps a whole facility with ``to_dict()``, returns
serial numbers to anyone who may read the facility.

It goes by variable name, so it catches the usual way to write the mistake, not
every way. tests/integration/test_inventory_visibility.py checks what the routes
really return.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROUTES = Path(__file__).resolve().parents[2] / "src" / "core" / "api" / "routes"

#: Names only okw.py uses for a facility. Elsewhere they hold other records.
OKW_NAMES = {"record", "result"}

#: ``<file>.<function>`` that handles a whole facility, and why it may.
WHOLE_FACILITY: dict[str, str] = {
    "match.py._extract_facility_process_names_for_prefilter": "reads, never returned",
    "match.py._get_filtered_facilities": "reads to filter, never returned",
    "match.py._matches_filters": "reads to filter, never returned",
    "match.py._perform_enhanced_matching": "its caller runs _hide_machines last",
    "okw.py.create_okw_facility": "answers the creator",
    "okw.py.okw_break_glass": "audited access to the full record",
    "okw.py.update_okw": "answers the creator, after require_ownership",
    "okw.py.upload_okw_file": "answers the creator",
    "okw_machines.py._readable_machines": "machines come from visible_inventories; "
    "the facility only adds revisions, for the creator",
    "okw_machines.py.draft_machine": "answers the creator, with the draft only",
}


def _handles_machines(tree: ast.AST, names: set[str]) -> set[str]:
    """Functions that read a facility's machines or dump all of it."""
    found: set[str] = set()
    for function in ast.walk(tree):
        if not isinstance(function, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        for node in ast.walk(function):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in ("equipment", "to_dict")
                and isinstance(node.value, ast.Name)
                and node.value.id in names
            ):
                found.add(function.name)
    return found


def _all_routes() -> set[str]:
    found: set[str] = set()
    for path in ROUTES.glob("*.py"):
        names = {"facility"} | (OKW_NAMES if path.name.startswith("okw") else set())
        tree = ast.parse(path.read_text(), filename=str(path))
        found |= {f"{path.name}.{name}" for name in _handles_machines(tree, names)}
    return found


def test_no_route_returns_machines_on_its_own_terms() -> None:
    undeclared = _all_routes() - set(WHOLE_FACILITY)
    assert not undeclared, (
        f"These handle a facility's machines themselves: {sorted(undeclared)}\n"
        "-> take the machine fields from okw_service.visible_inventories(...), or "
        "add a row to WHOLE_FACILITY saying why the whole facility is safe here."
    )


def test_every_exception_is_still_needed() -> None:
    stale = set(WHOLE_FACILITY) - _all_routes()
    assert not stale, f"No longer handle a whole facility, delete the row: {stale}"


def test_the_ratchet_can_actually_fail() -> None:
    def flagged(line: str) -> set[str]:
        return _handles_machines(ast.parse(f"async def r(): {line}"), {"facility"})

    assert flagged("return {'equipment': facility.equipment}") == {"r"}
    assert flagged("return facility.to_dict()") == {"r"}
    assert (
        flagged("return {'name': facility.name, **inventories[facility.id]}") == set()
    )

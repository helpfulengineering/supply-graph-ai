"""``ohm okw machine`` and ``ohm okw declared``: the machines of a facility."""

import json
import re
from pathlib import Path
from typing import Any, Optional

import click
import yaml

from ..core.models.okw import MachineStatus, RetiredReason
from .decorators import standard_cli_command


@click.group(name="machine")
def machine_group() -> None:
    """Register a facility's machines and keep them up to date.

    Only the account that created the facility can change them.
    """


@click.group(name="declared")
def declared_group() -> None:
    """Processes a facility says it can do, apart from its machines."""


def _command(help_text: str, epilog: Optional[str] = None):
    return standard_cli_command(
        help_text=help_text, epilog=epilog, async_cmd=True, add_llm_config=False
    )


async def _call(ctx, method: str, path: str, body=None, **params) -> dict[str, Any]:
    return await ctx.obj.api_client.request(
        method,
        f"/api/okw/{path}",
        json_data=body,
        params=params or None,
    )


def _show(response: dict[str, Any]) -> None:
    click.echo(json.dumps(response, indent=2, ensure_ascii=False, default=str))


_yes = click.option("--yes", "-y", is_flag=True, help="Do not ask first.")
_set = click.option(
    "--set",
    "assignments",
    multiple=True,
    metavar="FIELD=VALUE",
    help="A machine field, e.g. --set make=Formlabs. Repeat for more. An empty value "
    "clears it.",
)
_size = click.option(
    "--size",
    help="Largest part it takes: length x width x height, e.g. 335x200x300mm or 12x12in.",
)


def parse_size(text: str) -> dict[str, Any]:
    """'335x200x300mm' or '12x12in' as length, width, height and unit."""
    match = re.fullmatch(
        r"([\d.]+)x([\d.]+)(?:x([\d.]+))?\s*(mm|cm|m|in)?", text.strip().lower()
    )
    try:
        *lengths, unit = match.groups()
        size = {
            axis: float(length)
            for axis, length in zip(("length", "width", "height"), lengths)
            if length
        }
        if 0 in size.values():
            raise ValueError
    except (AttributeError, ValueError):
        raise click.BadParameter(f"'{text}' is not a size like 335x200x300mm")
    return {**size, "unit": unit or "mm"}


def _details(assignments: tuple[str, ...], size: Optional[str]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for assignment in assignments:
        field, equals, value = assignment.partition("=")
        if not equals:
            raise click.BadParameter(f"'{assignment}' is not FIELD=VALUE")
        # Structured values are written as YAML. Plain ones stay text, so that a
        # serial number like 0042 survives; the server reads numbers from text.
        structured = value[:1] in ("[", "{")
        details[field.strip()] = yaml.safe_load(value) if structured else value or None
    if size:
        details["size"] = parse_size(size)
    return details


def _read_machines(path: str) -> list[dict[str, Any]]:
    # JSON is YAML, so one parser reads both.
    try:
        content = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise click.ClickException(f"Cannot read {path}: {e}")
    # YAML reads 2027-01-10 as a date, which cannot be sent as JSON.
    content = json.loads(json.dumps(content, default=str))
    if isinstance(content, dict) and isinstance(content.get("machines"), list):
        content = content["machines"]
    machines = content if isinstance(content, list) else [content]
    if not machines or not all(isinstance(m, dict) for m in machines):
        raise click.ClickException(f"{path} must hold a machine or a list of machines")
    return machines


@machine_group.command("list")
@click.argument("facility_id")
@click.option("--include-retired", is_flag=True, help="Also list retired machines.")
@_command("List a facility's machines.")
@click.pass_context
async def machine_list(ctx, facility_id: str, include_retired: bool, **_):
    _show(
        await _call(
            ctx,
            "GET",
            f"{facility_id}/machines",
            include_retired=include_retired,
        )
    )


@machine_group.command("show")
@click.argument("facility_id")
@click.argument("machine_id")
@_command("Show one machine.")
@click.pass_context
async def machine_show(ctx, facility_id: str, machine_id: str, **_):
    _show(await _call(ctx, "GET", f"{facility_id}/machines/{machine_id}"))


@machine_group.command("draft")
@click.argument("facility_id")
@_set
@_size
@_command("Check a machine without registering it.")
@click.pass_context
async def machine_draft(ctx, facility_id: str, assignments, size, **_):
    details = _details(assignments, size)
    _show(await _call(ctx, "POST", f"{facility_id}/machines/draft", details))


@machine_group.command("add")
@click.argument("facility_id")
@click.option(
    "--file",
    "file_path",
    type=click.Path(exists=True, dir_okay=False),
    help="JSON or YAML: one machine, or a list of up to 100.",
)
@_set
@_size
@_yes
@_command(
    "Register machines. Each is checked first, and nothing is registered until you "
    "agree.",
    epilog="""
    Examples:
      ohm okw machine add 123e4567-… --set manufacturing_process="resin printing" --set make=Formlabs --set model="Form 3L" --size 335x200x300mm
      ohm okw machine add 123e4567-… --file workshop.yaml
    """,
)
@click.pass_context
async def machine_add(
    ctx, facility_id: str, file_path, assignments, size, yes: bool, **_
):
    details = _details(assignments, size)
    if bool(file_path) == bool(details):
        raise click.UsageError("Give either --file, or --set and --size")
    kind = "import" if file_path else "manual"
    machines = [
        {"source": {"kind": kind}, **machine}
        for machine in (_read_machines(file_path) if file_path else [details])
    ]

    refused = False
    for number, machine in enumerate(machines, 1):
        draft = await _call(ctx, "POST", f"{facility_id}/machines/draft", machine)
        stored = draft["machine"]
        name = stored.get("name") or " ".join(
            filter(None, (stored.get("make"), stored.get("model")))
        )
        times = f" × {machine['count']}" if machine.get("count", 1) != 1 else ""
        click.echo(f"{number}. {name or '(no name)'}{times}: {draft['summary']}")
        for label, issues in (
            ("error", draft["errors"]),
            ("warning", draft["warnings"]),
        ):
            for issue in issues:
                click.echo(f"   {label}: {issue['field']}: {issue['message']}")
        if draft["missing"]:
            click.echo(f"   not given: {', '.join(draft['missing'])}")
        refused = refused or bool(draft["errors"])
    if refused:
        raise click.ClickException("Nothing was registered. Fix the errors first.")
    if not yes:
        click.confirm("Register these machines?", abort=True)
    _show(await _call(ctx, "POST", f"{facility_id}/machines", {"machines": machines}))


@machine_group.command("update")
@click.argument("facility_id")
@click.argument("machine_id")
@_set
@_size
@_command("Change a machine's details. Fields you do not name are kept.")
@click.pass_context
async def machine_update(
    ctx, facility_id: str, machine_id: str, assignments, size, **_
):
    details = _details(assignments, size)
    _show(await _call(ctx, "PATCH", f"{facility_id}/machines/{machine_id}", details))


@machine_group.command("status")
@click.argument("facility_id")
@click.argument("machine_id")
@click.argument("status", type=click.Choice([s.value for s in MachineStatus]))
@click.option("--expected-return", help="With down: the date, as YYYY-MM-DD.")
@click.option(
    "--reason",
    type=click.Choice([r.value for r in RetiredReason]),
    help="With retired: why.",
)
@click.option(
    "--replaced-by", help="With retired: the ID of the machine that took over."
)
@_command("Say whether a machine can be used. Only operational ones match.")
@click.pass_context
async def machine_status(
    ctx,
    facility_id: str,
    machine_id: str,
    status: str,
    expected_return,
    reason,
    replaced_by,
    **_,
):
    body = {
        "status": status,
        "expected_return": expected_return,
        "retired_reason": reason,
        "replaced_by": replaced_by,
    }
    _show(await _call(ctx, "PUT", f"{facility_id}/machines/{machine_id}/status", body))


@machine_group.command("replace")
@click.argument("facility_id")
@click.argument("machine_id")
@_set
@_size
@_command("Register a new machine and retire this one, in one step.")
@click.pass_context
async def machine_replace(
    ctx, facility_id: str, machine_id: str, assignments, size, **_
):
    new = {"source": {"kind": "manual"}, **_details(assignments, size)}
    path = f"{facility_id}/machines/{machine_id}/replace"
    _show(await _call(ctx, "POST", path, {"machine": new}))


@machine_group.command("split")
@click.argument("facility_id")
@click.argument("machine_id")
@_command("Give each machine of a group (quantity above one) its own entry.")
@click.pass_context
async def machine_split(ctx, facility_id: str, machine_id: str, **_):
    _show(await _call(ctx, "POST", f"{facility_id}/machines/{machine_id}/split", {}))


@machine_group.command("remove")
@click.argument("facility_id")
@click.argument("machine_id")
@_yes
@_command("Remove a machine for good. To keep a record of it, use status retired.")
@click.pass_context
async def machine_remove(ctx, facility_id: str, machine_id: str, yes: bool, **_):
    if not yes:
        click.confirm("Remove this machine for good?", abort=True)
    _show(await _call(ctx, "DELETE", f"{facility_id}/machines/{machine_id}"))


@declared_group.command("remove")
@click.argument("facility_id")
@click.argument("processes", nargs=-1, required=True)
@_command("Stop declaring processes the facility can no longer do.")
@click.pass_context
async def declared_remove(ctx, facility_id: str, processes: tuple[str, ...], **_):
    body = {"processes": list(processes)}
    _show(await _call(ctx, "POST", f"{facility_id}/declared-processes/remove", body))

"""Registering and managing the machines of a facility.

Anyone who may read the facility may read its machines, as far as its inventory
visibility allows. Only the account that created the facility may change them.
"""

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Annotated, AsyncIterator, Callable, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from ...models.auth import AuthenticatedUser
from ...models.machine_registry import (
    MachineChangeResponse,
    MachineDraftResponse,
    MachineInput,
    MachineListResponse,
    MachineStatusBody,
    MachineView,
    RegisterMachinesBody,
    RemoveDeclaredProcessesBody,
    ReplaceMachineBody,
    SplitMachineBody,
    UpdateMachineBody,
)
from ...models.okw import ManufacturingFacility
from ...services import machine_registry as registry
from ...services.okw_service import OKWService
from ..constants.openapi import RESPONSES_400_401_422_500
from ..dependencies import can_read, get_viewer, require_write, viewer_scope
from .okw import get_okw_service

router = APIRouter(
    responses={
        **RESPONSES_400_401_422_500,
        403: {"description": "Someone else created this facility"},
        404: {"description": "No such facility or machine, or you may not see it"},
        412: {"description": "It changed since the expected revision"},
    }
)

FacilityId = Annotated[UUID, Path(description="The facility")]
MachineId = Annotated[str, Path(description="The machine")]
Service = Annotated[OKWService, Depends(get_okw_service)]
Viewer = Annotated[Optional[AuthenticatedUser], Depends(get_viewer)]
Writer = Annotated[Optional[AuthenticatedUser], Depends(require_write)]


@asynccontextmanager
async def _as_http_errors() -> AsyncIterator[None]:
    try:
        yield
    except LookupError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(e))
    except registry.RevisionConflict as e:
        raise HTTPException(status.HTTP_412_PRECONDITION_FAILED, detail=str(e))
    except registry.MachineErrors as e:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"errors": [error.model_dump() for error in e.errors]},
        )


async def _change(
    okw_service: OKWService,
    facility_id: UUID,
    user: Optional[AuthenticatedUser],
    change: Callable[[ManufacturingFacility], ManufacturingFacility],
    machine_id: Optional[str] = None,
) -> MachineChangeResponse:
    async with _as_http_errors():
        before, after = await okw_service.edit(
            facility_id, await viewer_scope(user), change
        )
    known = {machine.id: machine for machine in before.equipment}
    return MachineChangeResponse(
        machines=[
            MachineView(machine=machine.to_dict(), revision=machine.revision())
            for machine in after.equipment
            if machine.id == machine_id or machine != known.get(machine.id)
        ],
        narrowed_processes=registry.answered_only_in(after, before),
        leftover_declarations=registry.answered_only_in(before, after),
        revision=after.revision(),
    )


async def _readable_machines(
    okw_service: OKWService, facility_id: UUID, user: Optional[AuthenticatedUser]
) -> MachineListResponse:
    facility = await okw_service.get(facility_id)
    if facility is None or not await can_read(okw_service, facility_id, user):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {facility_id} not found",
        )
    inventory = (
        await okw_service.visible_inventories([facility], await viewer_scope(user))
    )[facility.id]
    revision = inventory.get("revision")
    return MachineListResponse(
        machines=[
            MachineView(
                machine=shown, revision=machine.revision() if revision else None
            )
            for shown, machine in zip(inventory["equipment"], facility.equipment)
        ],
        inventory_hidden=inventory["inventory_hidden"],
        revision=revision,
    )


@router.get(
    "/{id}/machines",
    response_model=MachineListResponse,
    summary="List a facility's machines",
)
async def list_machines(
    id: FacilityId,
    okw_service: Service,
    user: Viewer,
    include_retired: Annotated[
        bool, Query(description="Also list retired machines")
    ] = False,
) -> MachineListResponse:
    listed = await _readable_machines(okw_service, id, user)
    if not include_retired:
        listed.machines = [
            m for m in listed.machines if m.machine.get("status") != "retired"
        ]
    return listed


@router.post(
    "/{id}/machines/draft",
    response_model=MachineDraftResponse,
    summary="Check a machine before registering it",
    description="Stores nothing. Answers 200 even when there are errors; registering "
    "the same machine would be refused with those errors.",
)
async def draft_machine(
    body: MachineInput, id: FacilityId, okw_service: Service, user: Writer
) -> MachineDraftResponse:
    async with _as_http_errors():
        facility = await okw_service.owned_facility(id, await viewer_scope(user))
    check = registry.check_machine(body)
    with_it = replace(facility, equipment=[*facility.equipment, check.machine])
    return MachineDraftResponse(
        machine=check.machine.to_dict(),
        errors=check.errors,
        warnings=check.warnings,
        missing=check.missing,
        summary=check.summary,
        narrowed_processes=registry.answered_only_in(with_it, facility),
    )


@router.get(
    "/{id}/machines/{machine_id}",
    response_model=MachineView,
    summary="Get one machine",
)
async def get_machine(
    id: FacilityId, machine_id: MachineId, okw_service: Service, user: Viewer
) -> MachineView:
    for view in (await _readable_machines(okw_service, id, user)).machines:
        if view.machine.get("id") == machine_id:
            return view
    raise HTTPException(
        status.HTTP_404_NOT_FOUND,
        detail=f"No machine {machine_id} in this facility, or it is hidden from you",
    )


@router.post(
    "/{id}/machines",
    response_model=MachineChangeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register machines",
    description="Registers 1 to 100 machines. If one of them has an error, none is "
    "registered, and the 422 response lists every error.",
)
async def register_machines(
    body: RegisterMachinesBody, id: FacilityId, okw_service: Service, user: Writer
) -> MachineChangeResponse:
    def change(facility: ManufacturingFacility) -> ManufacturingFacility:
        registry.expect_revision(facility, body.expected_revision)
        return registry.register(facility, body.machines)

    return await _change(okw_service, id, user, change)


@router.patch(
    "/{id}/machines/{machine_id}",
    response_model=MachineChangeResponse,
    summary="Change a machine's details",
)
async def update_machine(
    body: UpdateMachineBody,
    id: FacilityId,
    machine_id: MachineId,
    okw_service: Service,
    user: Writer,
) -> MachineChangeResponse:
    return await _change(
        okw_service,
        id,
        user,
        lambda f: registry.update(f, machine_id, body),
        machine_id,
    )


@router.put(
    "/{id}/machines/{machine_id}/status",
    response_model=MachineChangeResponse,
    summary="Change a machine's status",
)
async def set_machine_status(
    body: MachineStatusBody,
    id: FacilityId,
    machine_id: MachineId,
    okw_service: Service,
    user: Writer,
) -> MachineChangeResponse:
    return await _change(
        okw_service,
        id,
        user,
        lambda f: registry.change_status(f, machine_id, body),
        machine_id,
    )


@router.post(
    "/{id}/machines/{machine_id}/replace",
    response_model=MachineChangeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Replace a machine",
    description="Registers the new machine and retires the old one, or does neither.",
)
async def replace_machine(
    body: ReplaceMachineBody,
    id: FacilityId,
    machine_id: MachineId,
    okw_service: Service,
    user: Writer,
) -> MachineChangeResponse:
    return await _change(
        okw_service,
        id,
        user,
        lambda f: registry.replace_machine(f, machine_id, body),
        machine_id,
    )


@router.post(
    "/{id}/machines/{machine_id}/split",
    response_model=MachineChangeResponse,
    summary="Split a group into single machines",
    description="For an entry with a quantity above one. Each machine gets an entry "
    "with a new ID. The serial number is not copied.",
)
async def split_machine(
    body: SplitMachineBody,
    id: FacilityId,
    machine_id: MachineId,
    okw_service: Service,
    user: Writer,
) -> MachineChangeResponse:
    return await _change(
        okw_service,
        id,
        user,
        lambda f: registry.split(f, machine_id, body.expected_revision),
        machine_id,
    )


@router.delete(
    "/{id}/machines/{machine_id}",
    response_model=MachineChangeResponse,
    summary="De-register a machine",
    description="Removes the entry for good. To keep a record of a machine that is "
    "gone, set its status to retired instead.",
)
async def deregister_machine(
    id: FacilityId,
    machine_id: MachineId,
    okw_service: Service,
    user: Writer,
    expected_revision: Annotated[
        Optional[str],
        Query(description="Refuse with 412 unless the machine still has this revision"),
    ] = None,
) -> MachineChangeResponse:
    return await _change(
        okw_service,
        id,
        user,
        lambda f: registry.deregister(f, machine_id, expected_revision),
    )


@router.post(
    "/{id}/declared-processes/remove",
    response_model=MachineChangeResponse,
    summary="Stop declaring processes",
    description="For the leftover_declarations a change reports, when the facility "
    "can no longer do them.",
)
async def remove_declared_processes(
    body: RemoveDeclaredProcessesBody,
    id: FacilityId,
    okw_service: Service,
    user: Writer,
) -> MachineChangeResponse:
    def change(facility: ManufacturingFacility) -> ManufacturingFacility:
        registry.expect_revision(facility, body.expected_revision)
        return registry.remove_declared(facility, body.processes)

    return await _change(okw_service, id, user, change)

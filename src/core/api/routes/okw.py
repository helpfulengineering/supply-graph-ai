import json
from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

import yaml
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
    status,
)

from ...models.auth import AuthenticatedUser
from ...models.okw import ManufacturingFacility
from ...models.provenance import (
    AttributionBody,
    BulkAttributionBody,
    BulkAttributionResponse,
    ProvenanceResponse,
    present_provenance,
)
from ...models.disclosure import (
    DisclosureAudience,
    DisclosureBody,
    DisclosurePreviewResponse,
    DisclosureProfile,
    DisclosureResponse,
    InventoryVisibilityBody,
    InventoryVisibilityResponse,
    inventory_level,
)
from ...models.visibility import (
    BulkVisibilityBody,
    BulkVisibilityResponse,
    VisibilityBody,
    VisibilityLevel,
    VisibilityResponse,
)
from ...matching.facility_offer import effective_processes
from ...services.machine_registry import RevisionConflict
from ...services.okw_service import OKWService
from ...taxonomy import taxonomy
from ...services.storage_service import StorageService
from src.config.security_policy import get_security_policy
from ...services.auth_service import AuthenticationService

from ..models.inventory import (
    BreakGlassRequest,
    InventoryData,
    InventoryResponse,
    InventoryRow,
)
from ...utils.logging import get_logger
from ..dependencies import (
    can_read,
    created_by,
    require_admin,
    created_by_did,
    get_optional_user,
    get_viewer,
    attribute_existing,
    require_ownership,
    require_write,
    resolve_provenance,
    set_attribution_each,
    set_visibility_each,
    viewer_scope,
)
from ..constants.client_errors import (
    ERROR_NO_FILE_PROVIDED,
    ERROR_UNSUPPORTED_YAML_JSON_FILE,
    format_invalid_file_format_detail,
)
from ..constants.openapi import RESPONSES_400_401_422_500
from ..decorators import (
    paginated_response,
    track_performance,
)
from ..error_handlers import create_error_response

# Import new standardized components
from ..models.base import (
    APIStatus,
    PaginatedResponse,
    PaginationInfo,
    PaginationParams,
    SuccessResponse,
    ValidationResult,
)
from ..models.okw.request import OKWExtractRequest, OKWUpdateRequest, OKWValidateRequest
from ..models.okw.response import (
    Capability,
    NetworkSpacesResponse,
    OKWExportResponse,
    OKWExtractResponse,
    OKWListResponse,
    OKWResponse,
    OKWTemplateResponse,
    OKWUploadResponse,
)

# Set up logging
logger = get_logger(__name__)

# Create router with standardized patterns
router = APIRouter(
    tags=["okw"],
    responses=RESPONSES_400_401_422_500,
)


# Service dependencies
async def get_storage_service() -> StorageService:
    """Get storage service instance."""
    return await StorageService.get_instance()


async def get_okw_service() -> OKWService:
    """Get OKW service instance."""
    return await OKWService.get_instance()


# Declared before any /{id} route: FastAPI matches in declaration order,
# so a literal path registered after a path-param one is swallowed by it —
# /inventory arrived as id="inventory" and 422'd on UUID parsing.
@router.post(
    "/{record_id}/break-glass",
    response_model=OKWResponse,
    summary="Read one private facility, recorded against the reader",
)
async def okw_break_glass(
    record_id: str,
    payload: BreakGlassRequest,
    user: AuthenticatedUser = Depends(require_admin),
    okw_service: OKWService = Depends(get_okw_service),
) -> Any:
    """Read one private record, on the record, with a reason.

    An admin's standing scope is unchanged: they still do not read private
    records. This is the exception, and it is deliberately expensive to use
    rather than impossible — crisis is when an operator may genuinely need to
    recover someone's work for them.

    The cost is the admin's anonymity, not the user's privacy. Every successful
    access writes an ``admin_access`` attestation naming the admin, the record
    and the reason, whose subject is the record's OWNER, so they can see it.
    """
    policy = get_security_policy()
    if not policy.admin_break_glass:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Break-glass access is disabled in "
                f"{policy.mode.value} mode; an admin does not read private records"
            ),
        )

    # Checked before the read, not after: the accounting is the price of the
    # access, so a node that cannot record it does not get to make it. Failing
    # afterwards would mean the record had already been read.
    svc = await AuthenticationService.get_instance()
    if not svc.can_record_admin_access():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "This node holds no identity to sign the access record with, "
                "so break-glass is unavailable — the record of the access is "
                "the condition of making it"
            ),
        )

    record = await okw_service.get(record_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Record not found"
        )

    owner_did = await okw_service.owner_did(record_id)

    await svc.record_admin_access(
        user=user,
        record_id=str(record_id),
        record_type="okw",
        owner_did=owner_did,
        reason=payload.reason,
    )
    return OKWResponse.model_validate(
        {
            **(record.to_dict() if hasattr(record, "to_dict") else record),
            "status": APIStatus.SUCCESS,
            "message": "OKW facility opened under break-glass",
        }
    )


@router.get(
    "/inventory",
    response_model=InventoryResponse,
    summary="Enumerate every facility without reading any",
)
async def okw_inventory(
    _admin: object = Depends(require_admin),
    okw_service: OKWService = Depends(get_okw_service),
) -> InventoryResponse:
    """Metadata only — see the OKH inventory route for why that is enough."""
    rows = await okw_service.inventory()
    return InventoryResponse(
        status=APIStatus.SUCCESS,
        message="OKW inventory",
        data=InventoryData(
            rows=[InventoryRow(**row) for row in rows],
            total=len(rows),
            private_total=sum(1 for r in rows if r["visibility"] == "private"),
        ),
    )


@router.get("/search", response_model=OKWListResponse)
async def search_okw(
    location: Optional[str] = Query(
        None, description="Geographic location to search near"
    ),
    capabilities: Optional[List[str]] = Query(
        None, description="Required capabilities"
    ),
    materials: Optional[List[str]] = Query(None, description="Required materials"),
    access_type: Optional[str] = Query(None, description="Access type filter"),
    facility_status: Optional[str] = Query(None, description="Facility status filter"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Results per page"),
    mine: bool = Query(
        False, description="Only facilities you created, whatever their visibility"
    ),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    """Search for facilities by criteria. Uses OKWService so only objects under okw/ are considered."""
    try:
        # Load all OKW facilities from the service (scoped to okw/ prefix via SmartFileDiscovery)
        facilities = []
        fetch_page = 1
        fetch_page_size = 500
        scope = await viewer_scope(user)
        owned: set[UUID] = set()
        while True:
            batch, total = await okw_service.list(
                page=fetch_page,
                page_size=fetch_page_size,
                filter_params=None,
                viewer=scope,
                mine=mine,
                owned=owned,
            )
            facilities.extend(batch)
            if len(batch) < fetch_page_size or len(facilities) >= total:
                break
            fetch_page += 1

        logger.info(
            f"Loaded {len(facilities)} OKW facilities from service (okw/ only)."
        )

        # Apply search filters
        filtered_facilities = []
        logger.info(
            f"Applying filters: access_type='{access_type}', facility_status='{facility_status}', location='{location}'"
        )

        for facility in facilities:
            logger.debug(
                f"Checking facility: {facility.name} (access_type: {facility.access_type})"
            )

            # Location filter
            if location and location.lower() not in str(facility.location).lower():
                logger.debug(f"  Filtered out by location: {facility.name}")
                continue

            # Capabilities filter
            if capabilities:
                offered = effective_processes(facility)
                if not any(taxonomy.normalize(cap) in offered for cap in capabilities):
                    logger.debug(f"  Filtered out by capabilities: {facility.name}")
                    continue

            # Materials filter
            if materials:
                facility_materials = [mat.lower() for mat in facility.typical_materials]
                if not any(mat.lower() in facility_materials for mat in materials):
                    logger.debug(f"  Filtered out by materials: {facility.name}")
                    continue

            # Access type filter
            if access_type:
                facility_access_type = facility.access_type.value.lower()
                filter_access_type = access_type.lower()
                logger.debug(
                    f"  Comparing access_type: '{facility_access_type}' vs '{filter_access_type}'"
                )
                if facility_access_type != filter_access_type:
                    logger.debug(f"  Filtered out by access_type: {facility.name}")
                    continue

            # Facility status filter
            if (
                facility_status
                and facility.facility_status.value.lower() != facility_status.lower()
            ):
                logger.debug(f"  Filtered out by facility_status: {facility.name}")
                continue

            logger.debug(f"  Facility passed all filters: {facility.name}")
            filtered_facilities.append(facility)

        # Apply pagination
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paginated_facilities = filtered_facilities[start_idx:end_idx]

        inventories = await okw_service.visible_inventories(
            paginated_facilities, scope, owned
        )

        # Convert to response format
        results = []
        for facility in paginated_facilities:
            # Convert Location object to dict for serialization
            location_dict = (
                facility.location.to_dict()
                if hasattr(facility.location, "to_dict")
                else {
                    "address": (
                        facility.location.address.to_dict()
                        if hasattr(facility.location.address, "to_dict")
                        else {
                            "street": getattr(facility.location.address, "street", ""),
                            "city": getattr(facility.location.address, "city", ""),
                            "region": getattr(facility.location.address, "region", ""),
                            "postal_code": getattr(
                                facility.location.address, "postal_code", ""
                            ),
                            "country": getattr(
                                facility.location.address, "country", ""
                            ),
                        }
                    ),
                    "coordinates": (
                        facility.location.coordinates().to_dict()
                        if hasattr(facility.location, "coordinates")
                        and facility.location.coordinates()
                        else None
                    ),
                }
            )

            # Convert facility_status and access_type to strings if they're enums
            facility_status_str = (
                facility.facility_status.value
                if hasattr(facility.facility_status, "value")
                else str(facility.facility_status)
            )
            access_type_str = (
                facility.access_type.value
                if hasattr(facility.access_type, "value")
                else str(facility.access_type)
            )

            # Create OKWResponse object with all required fields
            okw_response = OKWResponse(
                status=APIStatus.SUCCESS,
                message="OKW facility retrieved successfully",
                id=facility.id,
                name=facility.name,
                visibility=(await okw_service.get_visibility(facility.id)).value,
                location=location_dict,
                facility_status=facility_status_str,
                access_type=access_type_str,
                manufacturing_processes=facility.manufacturing_processes or [],
                effective_processes=effective_processes(facility),
                **inventories[facility.id],
                typical_materials=(
                    [
                        mat.to_dict() if hasattr(mat, "to_dict") else mat
                        for mat in facility.typical_materials
                    ]
                    if facility.typical_materials
                    else []
                ),
                owner=(
                    facility.owner.to_dict()
                    if facility.owner and hasattr(facility.owner, "to_dict")
                    else None
                ),
                contact=(
                    facility.contact.to_dict()
                    if facility.contact and hasattr(facility.contact, "to_dict")
                    else None
                ),
                description=facility.description,
                opening_hours=facility.opening_hours,
                date_founded=(
                    facility.date_founded.isoformat() if facility.date_founded else None
                ),
                wheelchair_accessibility=facility.wheelchair_accessibility,
                typical_batch_size=(
                    str(facility.typical_batch_size)
                    if facility.typical_batch_size
                    else None
                ),
                floor_size=facility.floor_size,
                storage_capacity=facility.storage_capacity,
                certifications=facility.certifications or [],
                domain=facility.domain,
            )

            results.append(okw_response)

        return OKWListResponse(
            results=results,
            total=len(filtered_facilities),
            page=page,
            page_size=page_size,
        )

    except Exception as e:
        logger.error(f"Error searching OKW facilities: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error searching OKW facilities: {str(e)}"
        )


@router.get(
    "/schema",
    response_model=OKWExportResponse,
    summary="Get OKW JSON Schema",
    description="""
    Get the JSON schema for the OKW (OpenKnowWhere) domain model in canonical format.
    
    This endpoint generates a JSON schema that represents the complete structure
    of the ManufacturingFacility dataclass, including all fields, types, and constraints.
    
    **Features:**
    - Canonical JSON Schema format (draft-07)
    - Complete type definitions
    - Required field specifications
    - Nested object schemas
    """,
)
@router.get(
    "/export",
    response_model=OKWExportResponse,
    summary="Export OKW JSON Schema",
    description="""
    Export the JSON schema for the OKW (OpenKnowWhere) domain model in canonical format.
    
    This endpoint generates a JSON schema that represents the complete structure
    of the ManufacturingFacility dataclass, including all fields, types, and constraints.
    
    **Features:**
    - Canonical JSON Schema format (draft-07)
    - Complete type definitions
    - Required field specifications
    - Nested object schemas
    """,
)
async def export_okw_schema(http_request: Request = None) -> Any:
    """Export OKW domain model as JSON schema."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        from ...models.okw import ManufacturingFacility
        from ...utils.schema_generator import generate_json_schema

        # Generate JSON schema from ManufacturingFacility dataclass
        schema = generate_json_schema(
            ManufacturingFacility, title="ManufacturingFacility"
        )

        logger.info(
            "OKW schema exported successfully",
            extra={
                "request_id": request_id,
                "schema_title": schema.get("title"),
                "schema_version": schema.get("$schema"),
            },
        )

        return OKWExportResponse(
            success=True,
            message="OKW schema exported successfully",
            json_schema=schema,
            schema_version=schema.get(
                "$schema", "http://json-schema.org/draft-07/schema#"
            ),
            model_name="ManufacturingFacility",
        )

    except Exception as e:
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error exporting OKW schema: {str(e)}",
            extra={
                "request_id": request_id,
                "error": str(e),
                "error_type": type(e).__name__,
            },
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.get(
    "/template",
    response_model=OKWTemplateResponse,
    summary="Get blank OKW facility template",
    description="""
    Return a blank OKW facility template as a JSON object.

    All fields are shown with their zero/empty/null defaults so the user can
    fill them in and then validate with ``POST /api/okw/validate``.
    """,
)
async def get_okw_template(http_request: Request = None) -> Any:
    """Return a blank OKW facility template dict."""
    from ...utils.template_builder import okw_blank_template

    template = okw_blank_template()
    return {
        "success": True,
        "template": template,
        "model_name": "ManufacturingFacility",
    }


@router.get(
    "/spaces",
    response_model=NetworkSpacesResponse,
    summary="Unified network surface (local OKW ∪ Maps of Making), server-filtered",
    description="""
    Return the unified network surface for the map + list views: local OKW
    facilities unioned with Maps of Making (MoM) spaces, source-labeled and
    projected to a common shape `{id, name, lat, lon, city, region, country,
    source, status, processes, url, visibility}` — `visibility` is null for MoM.

    Server-side filters:
    - Cross-source (hard): `country`, `city`, `process` (canonical id), `source`
      (`local`|`mom`), `status`.
    - Local-only (soft): `region`, `access_type` — spaces that can't express the
      axis (e.g. MoM) are kept, flagged `ambiguous`, and sorted last rather than
      excluded.

    Local facilities are scoped to the caller: shareable ones, `members` ones
    for a signed-in account, and the caller's own.

    Local facilities without coordinates are counted in `dropped_no_coords`. MoM
    comes from a 24h TTL cache and degrades gracefully (`mom_available: false`).
    `include_mom=false` returns local only; `force_refresh=true` refreshes MoM.
    """,
)
async def get_okw_spaces(
    include_mom: bool = True,
    force_refresh: bool = False,
    country: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    process: Optional[str] = Query(None, description="Canonical OHM process id"),
    source: Optional[str] = Query(None, description='"local" or "mom"'),
    status: Optional[str] = Query(None),
    region: Optional[str] = Query(None),
    access_type: Optional[str] = Query(None),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    """Return the unified, server-filtered network surface (local OKW ∪ MoM)."""
    try:
        data = await okw_service.get_network_spaces(
            viewer=await viewer_scope(user),
            include_mom=include_mom,
            force_refresh=force_refresh,
            country=country,
            city=city,
            process=process,
            source=source,
            status=status,
            region=region,
            access_type=access_type,
        )
        return {"success": True, **data}
    except Exception as e:
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=None,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(f"Error building OKW network spaces: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.get(
    "/kitchens",
    response_model=PaginatedResponse,
    summary="List Kitchens",
    description="""
    Get a paginated list of cooking-domain kitchen capabilities found under
    the okw/ prefix.

    Read-only browse surface for a cooking-domain instance — no create,
    edit, or delete. See ``OKWService.list_kitchens()``.
    """,
)
@paginated_response(default_page_size=20, max_page_size=100)
async def list_kitchens(
    http_request: Request,
    pagination: PaginationParams = Depends(),
    okw_service: OKWService = Depends(get_okw_service),
) -> Any:
    """List cooking-domain kitchens (paginated, read-only)."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        kitchens = await okw_service.list_kitchens()
        total = len(kitchens)
        start = (pagination.page - 1) * pagination.page_size
        page_items = kitchens[start : start + pagination.page_size]

        total_pages = (total + pagination.page_size - 1) // pagination.page_size

        pagination_info = PaginationInfo(
            page=pagination.page,
            page_size=pagination.page_size,
            total_items=total,
            total_pages=total_pages,
            has_next=pagination.page < total_pages,
            has_previous=pagination.page > 1,
        )

        return PaginatedResponse(
            status=APIStatus.SUCCESS,
            message="Kitchens listed successfully",
            pagination=pagination_info,
            items=[kitchen.to_dict() for kitchen in page_items],
            request_id=request_id,
        )

    except Exception as e:
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error listing kitchens: {str(e)}",
            extra={
                "request_id": request_id,
                "error": str(e),
                "error_type": type(e).__name__,
            },
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.get("/{id}", response_model=OKWResponse)
async def get_okw(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    """Get an OKW facility by ID"""
    try:
        facility = await okw_service.get(id)
        if not facility:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKW facility with ID {id} not found",
            )

        # Only those who could list it may read it. 404 rather than 403 so the
        # response does not confirm that the id exists.
        if not await can_read(okw_service, id, user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKW facility with ID {id} not found",
            )

        inventories = await okw_service.visible_inventories(
            [facility], await viewer_scope(user)
        )

        # Convert to response format
        location_dict = (
            facility.location.to_dict()
            if hasattr(facility.location, "to_dict")
            else {
                "address": (
                    facility.location.address.to_dict()
                    if hasattr(facility.location.address, "to_dict")
                    else {
                        "street": getattr(facility.location.address, "street", ""),
                        "city": getattr(facility.location.address, "city", ""),
                        "region": getattr(facility.location.address, "region", ""),
                        "postal_code": getattr(
                            facility.location.address, "postal_code", ""
                        ),
                        "country": getattr(facility.location.address, "country", ""),
                    }
                ),
                "coordinates": {
                    "latitude": getattr(facility.location, "latitude", None),
                    "longitude": getattr(facility.location, "longitude", None),
                },
            }
        )

        # Convert facility_status and access_type to strings if they're enums
        facility_status_str = (
            facility.facility_status.value
            if hasattr(facility.facility_status, "value")
            else str(facility.facility_status)
        )
        access_type_str = (
            facility.access_type.value
            if hasattr(facility.access_type, "value")
            else str(facility.access_type)
        )

        # Return OKWResponse with fields at top level (not nested in data)
        return OKWResponse(
            status=APIStatus.SUCCESS,
            message="OKW facility retrieved successfully",
            id=facility.id,
            name=facility.name,
            location=location_dict,
            facility_status=facility_status_str,
            access_type=access_type_str,
            manufacturing_processes=facility.manufacturing_processes or [],
            effective_processes=effective_processes(facility),
            **inventories[facility.id],
            typical_materials=(
                [
                    mat.to_dict() if hasattr(mat, "to_dict") else mat
                    for mat in facility.typical_materials
                ]
                if facility.typical_materials
                else []
            ),
            owner=(
                facility.owner.to_dict()
                if facility.owner and hasattr(facility.owner, "to_dict")
                else None
            ),
            contact=(
                facility.contact.to_dict()
                if facility.contact and hasattr(facility.contact, "to_dict")
                else None
            ),
            description=facility.description,
            opening_hours=facility.opening_hours,
            date_founded=(
                facility.date_founded.isoformat() if facility.date_founded else None
            ),
            wheelchair_accessibility=facility.wheelchair_accessibility,
            typical_batch_size=(
                str(facility.typical_batch_size)
                if facility.typical_batch_size
                else None
            ),
            floor_size=facility.floor_size,
            storage_capacity=facility.storage_capacity,
            certifications=facility.certifications or [],
            domain=facility.domain,  # Include domain field
            request_id=None,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting OKW facility {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error getting OKW facility: {str(e)}"
        )


@router.get(
    "/{id}/spaceapi",
    summary="Publish a facility as a SpaceAPI document",
    description="""
    Serve one facility as the SpaceAPI document Maps of Making ingests.

    Register the URL once at https://mapsofmaking.org and MoM re-polls it every
    ten minutes, so enrichment done here reaches the map without re-entry.

    Only facilities set to `public` visibility are served; anything else answers
    404. The document carries coordinates, not a street address.
    """,
)
async def get_okw_spaceapi(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
) -> Any:
    """Serve a facility as a SpaceAPI document for Maps of Making to poll.

    Takes no viewer dependency, unlike its sibling reads: what this endpoint
    publishes does not vary by caller, and signing in does not reveal a record
    the owner has not chosen to publish. Preview an unpublished document with
    ``ohm okw spaceapi`` instead.
    """
    try:
        facility = await okw_service.get(id)
        visibility = await okw_service.get_visibility(id) if facility else None

        # `public`, not is_shareable() — deliberately stricter than the sibling
        # reads. is_shareable() also admits `followers`, which means follow-gated
        # federation sync where the receiving node decides what to re-share; an
        # open third-party map is categorically broader than that. It matters
        # concretely rather than theoretically: records predating Slice 4 carry
        # no visibility object and resolve to `followers` via LEGACY_VISIBILITY,
        # and the seeded dataset writes straight to storage, so the looser gate
        # would publish the entire seed to a live public map on behalf of people
        # who never made that choice.
        if not facility or visibility != VisibilityLevel.PUBLIC:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKW facility with ID {id} not found",
            )

        # Returned bare rather than wrapped in OKWResponse: MoM's validator
        # reads the SpaceAPI keys at the root of the document.
        return facility.to_spaceapi_json()

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error building SpaceAPI document for {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error building SpaceAPI document: {str(e)}"
        )


@router.get(
    "",
    response_model=PaginatedResponse,
    summary="List OKW Facilities",
    description="""
    Get a paginated list of OpenKnowWhere facilities with enhanced capabilities.
    
    **Features:**
    - Paginated results with sorting and filtering
    - Enhanced error handling
    - Performance metrics
    - validation
    """,
)
@paginated_response(default_page_size=20, max_page_size=100)
async def list_okw(
    pagination: PaginationParams = Depends(),
    filter: Optional[str] = Query(None, description="Filter criteria"),
    mine: bool = Query(
        False, description="Only facilities you created, whatever their visibility"
    ),
    okw_service: OKWService = Depends(get_okw_service),
    http_request: Request = None,
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    """Enhanced OKW facility listing with pagination and metrics."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        # Call service to list OKW facilities
        scope = await viewer_scope(user)
        owned: set[UUID] = set()
        facilities, total = await okw_service.list(
            pagination.page,
            pagination.page_size,
            None,
            viewer=scope,
            mine=mine,
            owned=owned,
        )
        inventories = await okw_service.visible_inventories(facilities, scope, owned)

        # Convert ManufacturingFacility objects to dict format
        results = []
        for facility in facilities:
            # Convert Location object to dict for serialization
            location_dict = (
                facility.location.to_dict()
                if hasattr(facility.location, "to_dict")
                else {
                    "address": (
                        facility.location.address.to_dict()
                        if hasattr(facility.location.address, "to_dict")
                        else {
                            "street": getattr(facility.location.address, "street", ""),
                            "city": getattr(facility.location.address, "city", ""),
                            "region": getattr(facility.location.address, "region", ""),
                            "postal_code": getattr(
                                facility.location.address, "postal_code", ""
                            ),
                            "country": getattr(
                                facility.location.address, "country", ""
                            ),
                        }
                    ),
                    "coordinates": (
                        facility.location.coordinates().to_dict()
                        if hasattr(facility.location, "coordinates")
                        and facility.location.coordinates()
                        else None
                    ),
                }
            )

            facility_dict = {
                "id": str(facility.id),
                "name": facility.name,
                "location": location_dict,
                "facility_status": facility.facility_status,
                "access_type": facility.access_type,
                "manufacturing_processes": facility.manufacturing_processes,
                "effective_processes": effective_processes(facility),
                **inventories[facility.id],
                "typical_materials": facility.typical_materials,
                # A caller sees shareable facilities plus their own, so a
                # non-shareable row here is one of the caller's own — which is
                # what makes "created but not yet shared" findable in the UI.
                "visibility": (await okw_service.get_visibility(facility.id)).value,
            }
            results.append(facility_dict)

        # Create pagination info
        total_pages = (total + pagination.page_size - 1) // pagination.page_size

        # Create proper PaginatedResponse

        pagination_info = PaginationInfo(
            page=pagination.page,
            page_size=pagination.page_size,
            total_items=total,
            total_pages=total_pages,
            has_next=pagination.page < total_pages,
            has_previous=pagination.page > 1,
        )

        return PaginatedResponse(
            status=APIStatus.SUCCESS,
            message="OKW facilities listed successfully",
            pagination=pagination_info,
            items=results,
            request_id=request_id,
        )

    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error listing OKW facilities: {str(e)}",
            extra={
                "request_id": request_id,
                "error": str(e),
                "error_type": type(e).__name__,
            },
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.put("/{id}", response_model=OKWResponse)
async def update_okw(
    request: OKWUpdateRequest,
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    """Update an OKW facility"""
    try:
        # Check if facility exists
        existing_facility = await okw_service.get(id)
        if not existing_facility:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKW facility with ID {id} not found",
            )
        await require_ownership(
            await okw_service.owner_attribution(str(id)), user, "facility"
        )

        # Convert request to facility data
        facility_data = request.model_dump(exclude_unset=True)
        facility_data["id"] = str(id)  # Ensure ID is preserved

        # Update facility using service
        facility = await okw_service.update(
            id, facility_data, facility_data.pop("expected_revision", None)
        )

        # Convert to response format
        location_dict = (
            facility.location.to_dict()
            if hasattr(facility.location, "to_dict")
            else {
                "address": (
                    facility.location.address.to_dict()
                    if hasattr(facility.location.address, "to_dict")
                    else {
                        "street": getattr(facility.location.address, "street", ""),
                        "city": getattr(facility.location.address, "city", ""),
                        "region": getattr(facility.location.address, "region", ""),
                        "postal_code": getattr(
                            facility.location.address, "postal_code", ""
                        ),
                        "country": getattr(facility.location.address, "country", ""),
                    }
                ),
                "coordinates": {
                    "latitude": getattr(facility.location, "latitude", None),
                    "longitude": getattr(facility.location, "longitude", None),
                },
            }
        )

        return {
            "id": str(facility.id),
            "name": facility.name,
            "location": location_dict,
            "facility_status": facility.facility_status,
            "access_type": facility.access_type,
            "manufacturing_processes": facility.manufacturing_processes,
            "effective_processes": effective_processes(facility),
            "revision": facility.revision(),
            "equipment": (
                [eq.to_dict() for eq in facility.equipment]
                if facility.equipment
                else []
            ),
            "typical_materials": (
                [mat.to_dict() for mat in facility.typical_materials]
                if facility.typical_materials
                else []
            ),
        }

    except HTTPException:
        raise
    except RevisionConflict as e:
        raise HTTPException(status.HTTP_412_PRECONDITION_FAILED, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating OKW facility {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error updating OKW facility: {str(e)}"
        )


@router.delete("/{id}", response_model=SuccessResponse)
async def delete_okw(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    """Delete an OKW facility"""
    try:
        # Check if facility exists
        existing_facility = await okw_service.get(id)
        if not existing_facility:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKW facility with ID {id} not found",
            )
        await require_ownership(
            await okw_service.owner_attribution(str(id)), user, "facility"
        )

        # Delete facility using service
        success = await okw_service.delete(id)

        if success:
            return SuccessResponse(
                success=True, message=f"OKW facility with ID {id} deleted successfully"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to delete OKW facility with ID {id}",
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting OKW facility {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error deleting OKW facility: {str(e)}"
        )


@router.post(
    "/validate",
    response_model=ValidationResult,
    summary="Validate OKW Facility",
    description="""
    Validate an OKW facility with domain-aware validation and enhanced capabilities.
    
    Validates an OpenKnowWhere facility against domain-specific validation rules
    based on the specified quality level. The validation framework provides:
    
    - **Hobby Level**: Relaxed validation for makerspaces and hobby facilities
    - **Professional Level**: Standard validation for commercial manufacturing facilities  
    - **Medical Level**: Strict validation for medical device manufacturing facilities
    
    Returns detailed validation results including errors, warnings, and
    completeness scoring.
    """,
)
@track_performance("okw_validation")
async def validate_okw(
    request: OKWValidateRequest,
    quality_level: Optional[str] = Query(
        "professional", description="Quality level: hobby, professional, or medical"
    ),
    strict_mode: Optional[bool] = Query(
        False, description="Enable strict validation mode"
    ),
    okw_service: OKWService = Depends(get_okw_service),
    http_request: Request = None,
) -> Any:
    """Enhanced OKW validation with standardized patterns."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        # Use quality_level from query parameter, fallback to validation_context
        validation_context = (
            quality_level or request.validation_context or "professional"
        )

        logger.info(
            "Validating OKW facility",
            extra={
                "validation_context": validation_context,
                "strict_mode": strict_mode,
                "request_id": request_id,
            },
        )

        # Use common validation utility that validates against canonical ManufacturingFacility dataclass
        from ...validation.model_validator import validate_okw_facility

        validation_result = validate_okw_facility(
            content=request.content,
            quality_level=validation_context,
            strict_mode=strict_mode,
        )

        # Convert to API ValidationResult format
        api_result = validation_result.to_api_format()
        api_result["metadata"]["request_id"] = request_id

        return ValidationResult(**api_result)

    except ValueError as e:
        # Handle validation errors using standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            request_id=request_id,
            suggestion="Please check the validation parameters and try again",
        )
        logger.error(
            f"Validation error in OKW validation: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=error_response.model_dump(mode="json"),
        )
    except Exception as e:
        # Log unexpected errors using standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error validating OKW facility: {str(e)}",
            extra={
                "request_id": request_id,
                "error": str(e),
                "error_type": type(e).__name__,
            },
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.post("/extract", response_model=OKWExtractResponse)
@track_performance("okw_extract_capabilities")
async def extract_capabilities(
    request: OKWExtractRequest, http_request: Request = None
) -> Any:
    """
    Extract capabilities from an OKW object.

    This endpoint extracts manufacturing capabilities from OKW facility data
    using the domain-specific extractor. The extracted capabilities can be
    used for matching against OKH requirements.

    Args:
        request: OKW extract request containing facility data
        http_request: HTTP request object

    Returns:
        OKWExtractResponse with extracted capabilities

    Raises:
        HTTPException: If extraction fails or data is invalid
    """
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )
    start_time = datetime.now()

    try:
        # Get domain extractor from registry
        from ...registry.domain_registry import DomainRegistry

        # Determine domain (default to manufacturing for OKW)
        domain = "manufacturing"

        # Get extractor for domain
        extractor = DomainRegistry.get_extractor(domain)

        # Extract capabilities using extractor
        extraction_result = extractor.extract_capabilities(request.content)

        # Check if extraction was successful
        if not extraction_result.data:
            logger.warning(
                f"Extraction returned no data for OKW content",
                extra={"request_id": request_id},
            )
            return OKWExtractResponse(capabilities=[])

        # Extract capabilities from normalized data
        normalized_capabilities = extraction_result.data
        capabilities_list = []

        # Convert NormalizedCapabilities to List[Capability]
        # The content field contains the capabilities
        if hasattr(normalized_capabilities, "content"):
            content = normalized_capabilities.content

            # Extract capabilities array
            if isinstance(content, dict):
                capabilities_data = content.get("capabilities", [])

                # Convert to Capability objects
                for cap_data in capabilities_data:
                    if isinstance(cap_data, dict):
                        # Capability model only has type, parameters, limitations (no name field)
                        capability = Capability(
                            type=cap_data.get(
                                "process_name",
                                cap_data.get("name", cap_data.get("type", "process")),
                            ),
                            parameters=cap_data.get("parameters", {}),
                            limitations=cap_data.get("limitations", {}),
                        )
                        capabilities_list.append(capability)
                    elif isinstance(cap_data, Capability):
                        # Already a Capability object
                        capabilities_list.append(cap_data)

        # Calculate processing time
        processing_time = (datetime.now() - start_time).total_seconds()

        logger.info(
            f"Extracted {len(capabilities_list)} capabilities from OKW content",
            extra={
                "request_id": request_id,
                "capability_count": len(capabilities_list),
                "processing_time": processing_time,
            },
        )

        return OKWExtractResponse(capabilities=capabilities_list)

    except ValueError as e:
        # Invalid domain or extractor not found
        error_response = create_error_response(
            error=f"Invalid domain or extractor not available: {str(e)}",
            status_code=status.HTTP_400_BAD_REQUEST,
            request_id=request_id,
            suggestion="Please check the domain configuration",
        )
        logger.error(
            f"Extraction failed: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_response.model_dump(mode="json"),
        )

    except Exception as e:
        # Generic error handling
        error_response = create_error_response(
            error=f"Failed to extract capabilities: {str(e)}",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please check the OKW content format and try again",
        )
        logger.error(
            f"Extraction error: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.post(
    "/create",
    response_model=OKWUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create OKW Facility from JSON",
    description="""
    Create and store an OKW facility from a JSON body.

    Accepts a facility dictionary (e.g. collected via the interactive CLI wizard),
    validates it, and stores it. Returns the stored facility id and metadata.
    """,
)
async def create_okw_facility(
    request: OKWValidateRequest,
    author: Optional[str] = Query(
        None, description="Author DID or claimable external id (defaults to caller)"
    ),
    on_behalf_of: Optional[str] = Query(
        None, description="Space DID this facility is published on behalf of"
    ),
    okw_service: OKWService = Depends(get_okw_service),
    http_request: Request = None,
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    """Create and store an OKW facility from a JSON dict."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )
    try:
        facility = ManufacturingFacility.from_dict(request.content)
        try:
            facility.validate()
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"OKW validation failed: {str(e)}",
            )

        provenance = await resolve_provenance(user, author, on_behalf_of)
        result = await okw_service.create(
            facility,
            created_by=created_by(user),
            created_by_did=created_by_did(user),
            provenance=provenance,
        )
        result_dict = result.to_dict() if hasattr(result, "to_dict") else result
        okw_response = OKWResponse(**result_dict)

        return OKWUploadResponse(
            success=True,
            message="OKW facility created and stored successfully",
            okw=okw_response,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error creating OKW facility: {str(e)}",
            extra={"request_id": request_id},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error creating OKW facility: {str(e)}",
        )


@router.get(
    "/{id}/provenance",
    response_model=ProvenanceResponse,
    summary="Get OKW facility provenance",
    description="Return the authorship/publication provenance recorded for a facility. "
    "organisation_verified is this node's offline check of the evidence chain.",
)
async def get_okw_provenance(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
) -> Any:
    provenance = await okw_service.get_provenance(id)
    if provenance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No provenance recorded for this facility",
        )
    return present_provenance(provenance)


@router.put(
    "/{id}/attribution",
    response_model=ProvenanceResponse,
    summary="Attribute an existing facility to an organisation",
)
async def set_okw_attribution(
    body: AttributionBody,
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> ProvenanceResponse:
    """The owner, holding the affiliation, names the organisation. The facility is not rewritten."""
    if await okw_service.get(id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    await require_ownership(
        await okw_service.owner_attribution(str(id)), user, "facility"
    )
    provenance = await attribute_existing(
        user, await okw_service.get_provenance(id), body.on_behalf_of
    )
    return present_provenance(await okw_service.save_provenance(id, provenance))


@router.post(
    "/attribution",
    response_model=BulkAttributionResponse,
    summary="Attribute many facilities to an organisation",
)
async def set_okw_attribution_bulk(
    body: BulkAttributionBody,
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> BulkAttributionResponse:
    """One organisation for many facilities. Each id reports changed, not_yours, or not_found."""
    return BulkAttributionResponse(
        results=await set_attribution_each(
            okw_service, body.ids, body.on_behalf_of, user
        )
    )


@router.get(
    "/{id}/visibility",
    response_model=VisibilityResponse,
    summary="Get OKW facility visibility",
)
async def get_okw_visibility(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    if await okw_service.get(id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    level = await okw_service.get_visibility(id)
    # Same rule as GET /{id}: a caller who may not read it must not learn it exists.
    if not await can_read(okw_service, id, user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    return VisibilityResponse(id=id, visibility=level)


@router.put(
    "/{id}/visibility",
    response_model=VisibilityResponse,
    summary="Set OKW facility visibility",
    description="Set share policy: private (you only), members (signed-in accounts on this node), followers, or public.",
)
async def set_okw_visibility(
    body: VisibilityBody,
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    if await okw_service.get(id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    await require_ownership(
        await okw_service.owner_attribution(str(id)), user, "facility"
    )
    level = await okw_service.set_visibility(id, body.visibility)
    return VisibilityResponse(id=id, visibility=level)


@router.post(
    "/visibility",
    response_model=BulkVisibilityResponse,
    summary="Set visibility on many OKW facilities",
    description="Set one share policy on many facilities. Each id reports changed, "
    "not_yours (you did not create it), or not_found (missing, or you cannot see it).",
)
async def set_okw_visibility_bulk(
    body: BulkVisibilityBody,
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    return BulkVisibilityResponse(
        results=await set_visibility_each(okw_service, body.ids, body.visibility, user)
    )


@router.get(
    "/{id}/disclosure/preview",
    response_model=DisclosurePreviewResponse,
    summary="Preview redacted OKW projection for an audience",
    description=(
        "Returns the facility fields peers would see for the given audience. "
        "exported is false when visibility is private or does not match the audience."
    ),
)
async def preview_okw_disclosure(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    audience: DisclosureAudience = Query(
        DisclosureAudience.FOLLOWERS,
        description="Federation audience to preview",
    ),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    facility = await okw_service.get(id)
    if facility is None or not await can_read(okw_service, id, user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    preview = await okw_service.preview_disclosure(id, audience)
    # The audience asked about may be one the facility is not shared with yet.
    inventories = await okw_service.visible_inventories(
        [facility], await viewer_scope(user)
    )
    if inventories[facility.id]["inventory_hidden"]:
        preview["facility"].pop("equipment", None)
    return DisclosurePreviewResponse(**preview)


@router.get(
    "/{id}/disclosure",
    response_model=DisclosureResponse,
    summary="Get OKW disclosure profiles",
)
async def get_okw_disclosure(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    if await okw_service.get(id) is None or not await can_read(okw_service, id, user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    profile = await okw_service.get_disclosure(id)
    return DisclosureResponse(id=id, disclosure=profile)


@router.put(
    "/{id}/disclosure",
    response_model=DisclosureResponse,
    summary="Set OKW disclosure profiles",
    description="Field-group redaction for followers and public federation audiences.",
)
async def set_okw_disclosure(
    body: DisclosureBody,
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    if await okw_service.get(id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    await require_ownership(
        await okw_service.owner_attribution(str(id)), user, "facility"
    )
    current = await okw_service.get_disclosure(id)
    updated = current.model_copy(
        update={
            k: v
            for k, v in {
                "followers": body.followers,
                "public": body.public,
            }.items()
            if v is not None
        }
    )
    profile = await okw_service.set_disclosure(id, updated)
    return DisclosureResponse(id=id, disclosure=profile)


@router.get(
    "/{id}/inventory-visibility",
    response_model=InventoryVisibilityResponse,
    summary="Get who sees a facility's machines",
)
async def get_okw_inventory_visibility(
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> Any:
    if await okw_service.get(id) is None or not await can_read(okw_service, id, user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    return _inventory_visibility(
        id, await okw_service.get_disclosure(id), await okw_service.get_visibility(id)
    )


@router.put(
    "/{id}/inventory-visibility",
    response_model=InventoryVisibilityResponse,
    summary="Set who sees a facility's machines",
    description=(
        "private (you only), members (signed-in accounts on this node), followers, "
        "or public. Never wider than the facility's own visibility. Hidden machines "
        "still match designs. Serial numbers, owners, locations and notes are only "
        "ever returned to you."
    ),
)
async def set_okw_inventory_visibility(
    body: InventoryVisibilityBody,
    id: UUID = Path(..., title="The ID of the OKW facility"),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    if await okw_service.get(id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OKW facility with ID {id} not found",
        )
    await require_ownership(
        await okw_service.owner_attribution(str(id)), user, "facility"
    )
    current = await okw_service.get_disclosure(id)
    profile = await okw_service.set_disclosure(
        id, current.model_copy(update=dict(body))
    )
    return _inventory_visibility(id, profile, await okw_service.get_visibility(id))


def _inventory_visibility(
    id: UUID, profile: DisclosureProfile, visibility: VisibilityLevel
) -> InventoryVisibilityResponse:
    return InventoryVisibilityResponse(
        id=id,
        inventory_visibility=profile.inventory_visibility,
        effective=inventory_level(profile, visibility),
    )


@router.post(
    "/upload", response_model=OKWUploadResponse, status_code=status.HTTP_201_CREATED
)
async def upload_okw_file(
    okw_file: UploadFile = File(..., description="OKW file (YAML or JSON)"),
    description: Optional[str] = Form(
        None, description="Optional description for the uploaded OKW"
    ),
    tags: Optional[str] = Form(None, description="Comma-separated list of tags"),
    validation_context: Optional[str] = Form(
        None, description="Validation context (e.g., 'manufacturing', 'hobby')"
    ),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> Any:
    """
    Upload an OKW file

    Accepts a file upload (YAML or JSON) containing an OKW facility,
    validates it, and stores it for use in matching operations.
    """
    try:
        # Validate file type
        if not okw_file.filename:
            raise HTTPException(status_code=400, detail=ERROR_NO_FILE_PROVIDED)

        file_extension = okw_file.filename.lower().split(".")[-1]
        if file_extension not in ["yaml", "yml", "json"]:
            raise HTTPException(
                status_code=400,
                detail=ERROR_UNSUPPORTED_YAML_JSON_FILE,
            )

        # Read and parse the file content
        content = await okw_file.read()
        content_str = content.decode("utf-8")

        try:
            if file_extension == "json":
                okw_data = json.loads(content_str)
            else:  # yaml or yml
                okw_data = yaml.safe_load(content_str)
        except (json.JSONDecodeError, yaml.YAMLError) as e:
            raise HTTPException(
                status_code=400, detail=format_invalid_file_format_detail(e)
            )

        # Convert to ManufacturingFacility
        try:
            okw_facility = ManufacturingFacility.from_dict(okw_data)
        except Exception as e:
            raise HTTPException(
                status_code=400, detail=f"Invalid OKW facility: {str(e)}"
            )

        # Store the OKW facility
        try:
            result = await okw_service.create(
                okw_facility.to_dict(),
                created_by=created_by(user),
                created_by_did=created_by_did(user),
                provenance=await resolve_provenance(user),
            )
        except Exception as e:
            logger.error(f"Error storing OKW facility: {str(e)}")
            raise HTTPException(
                status_code=500, detail=f"Error storing OKW facility: {str(e)}"
            )

        # Convert result to OKWResponse format (result is a ManufacturingFacility object)
        location_dict = (
            result.location.to_dict()
            if hasattr(result.location, "to_dict")
            else (
                {
                    "address": (
                        result.location.address.to_dict()
                        if hasattr(result.location.address, "to_dict")
                        else {
                            "street": getattr(result.location.address, "street", ""),
                            "city": getattr(result.location.address, "city", ""),
                            "country": getattr(result.location.address, "country", ""),
                        }
                    )
                }
                if result.location
                else {}
            )
        )

        facility_status_str = (
            result.facility_status.value
            if hasattr(result.facility_status, "value")
            else str(result.facility_status)
        )
        access_type_str = (
            result.access_type.value
            if hasattr(result.access_type, "value")
            else str(result.access_type)
        )

        okw_response = OKWResponse(
            status=APIStatus.SUCCESS,
            message="OKW facility uploaded successfully",
            id=result.id,
            name=result.name,
            location=location_dict,
            facility_status=facility_status_str,
            access_type=access_type_str,
            equipment=(
                [
                    eq.to_dict() if hasattr(eq, "to_dict") else eq
                    for eq in result.equipment
                ]
                if result.equipment
                else []
            ),
            typical_materials=(
                [
                    mat.to_dict() if hasattr(mat, "to_dict") else mat
                    for mat in result.typical_materials
                ]
                if result.typical_materials
                else []
            ),
            owner=(
                result.owner.to_dict()
                if result.owner and hasattr(result.owner, "to_dict")
                else None
            ),
            contact=(
                result.contact.to_dict()
                if result.contact and hasattr(result.contact, "to_dict")
                else None
            ),
            description=result.description,
            opening_hours=result.opening_hours,
            date_founded=(
                result.date_founded.isoformat() if result.date_founded else None
            ),
            wheelchair_accessibility=result.wheelchair_accessibility,
            typical_batch_size=(
                str(result.typical_batch_size) if result.typical_batch_size else None
            ),
            floor_size=result.floor_size,
            storage_capacity=result.storage_capacity,
            certifications=result.certifications or [],
            request_id=None,
        )

        return OKWUploadResponse(
            success=True,
            message=f"OKW file '{okw_file.filename}' uploaded and stored successfully",
            okw=okw_response,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading OKW file: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

"""
Consolidated match API routes with standardized patterns.

This module combines the functionality from both match.py and match_enhanced.py
into a single, standardized API route file with enhanced error handling,
request validation, and response formatting.
"""

import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import UUID

import yaml
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError

from src.config.settings import (
    MATCHING_EAGER_INIT,
    MATCHING_INIT_TIMEOUT_SECONDS,
    MAX_DEPTH,
)

from ...domains.cooking.models import KitchenCapability
from ...models.match_explanation import (
    MatchExplanation,
    MatchStatus,
    RequirementMatchDetail,
)
from ...models.okh import OKHManifest
from ...models.okw import ManufacturingFacility
from ...registry.domain_registry import DomainRegistry
from ...services.auth_service import AuthenticationService
from ...services.domain_service import DomainDetector
from ...services.matching_service import MatchingService
from ...models.auth import AuthenticatedUser
from ..dependencies import created_by as owner_of
from ...models.visibility import ViewerScope
from ..dependencies import can_read, get_viewer, require_write, viewer_scope
from ...services.okh_service import OKHService
from ...services.okw_service import (
    MomSpace,
    OKWService,
    load_facilities_from_local_okw_json_dir,
    resolve_match_facilities,
    resolve_matching_local_okw_json_dir,
)
from ...services.storage_service import StorageService
from ...matching.facility_offer import effective_processes, facility_offer, is_open
from ...matching.machine_fit import PartSize
from ...matching.match_modes import MATCH_MODE_NESTED, MATCH_MODE_SINGLE_LEVEL
from ...taxonomy import taxonomy as _process_taxonomy
from ...utils.logging import get_logger
from ...utils.match_human_summary import build_match_human_summary
from ..constants.client_errors import (
    ERROR_NO_FILE_PROVIDED,
    ERROR_UNSUPPORTED_YAML_JSON_FILE,
    format_invalid_file_format_detail,
)
from ..constants.openapi import RESPONSES_400_401_422_500
from ..decorators import (
    api_endpoint,
    llm_endpoint,
    paginated_response,
    track_performance,
    validate_request,
)
from ..error_handlers import create_error_response, create_success_response

# Import new standardized components
from ..models.base import (
    PaginatedResponse,
    PaginationParams,
    SuccessResponse,
    ValidationResult,
)

# Import existing models and services
from ...services.contact_export import (
    contact_rows,
    export_filename,
    to_csv,
    to_json,
)
from ..models.match.request import (
    ContactExportRequest,
    FacilityMatchRequest,
    LargestPart,
    MatchRequest,
    SimulateRequest,
    ValidateMatchRequest,
)
from ..models.match.response import (
    FacilityDesignsResponse,
    MatchRunResponse,
    SimulateResponse,
)
from ..models.match.suggestion_codes import MATCH_SUGGESTION_CODES

# Create consolidated router
router = APIRouter(
    tags=["match"],
    responses=RESPONSES_400_401_422_500,
)

logger = get_logger(__name__)


# Service dependencies
async def get_matching_service() -> MatchingService:
    """Get matching service instance (initialized at startup when eager init is on)."""
    logger.info("Resolving matching service dependency")
    try:
        service = await asyncio.wait_for(
            MatchingService.get_instance(),
            timeout=MATCHING_INIT_TIMEOUT_SECONDS,
        )
        logger.info("Resolved matching service dependency")
        return service
    except asyncio.TimeoutError:
        logger.error(
            "Timed out initializing matching service dependency after %ss",
            MATCHING_INIT_TIMEOUT_SECONDS,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Matching service initialization timed out. "
                "The service may still be starting — retry shortly, or contact "
                "support with the request ID shown in this response."
            ),
        )


async def get_storage_service() -> StorageService:
    """Get storage service instance."""
    return await StorageService.get_instance()


async def get_okh_service() -> OKHService:
    """Get OKH service instance."""
    return await OKHService.get_instance()


async def get_okw_service() -> OKWService:
    """Get OKW service instance."""
    return await OKWService.get_instance()


# Main matching endpoint (enhanced version)
@router.post(
    "",
    status_code=status.HTTP_200_OK,
    response_model=MatchRunResponse,
    # human_summary is written only when the request asked for it. Declaring it
    # optional types it; without this the model would add it back as null, and
    # the payload would no longer be what the route returned.
    response_model_exclude_unset=True,
    summary="Enhanced Requirements Matching (Domain-Aware)",
    description="""
    Enhanced endpoint for matching requirements with capabilities across multiple domains.
    
    **Supported Domains:**
    - **Manufacturing**: Match OKH requirements with OKW capabilities
    - **Cooking**: Match recipe requirements with kitchen capabilities
    
    **Domain Auto-Detection:**
    The endpoint automatically detects the domain from the input data structure:
    - Manufacturing domain: Detected from OKH manifest structure (title, version, manufacturing_specs)
    - Cooking domain: Detected from recipe structure (ingredients, instructions, name)
    
    You can also explicitly specify the domain using the `domain` field in the request.
    
    **This endpoint provides:**
    - Standardized request/response formats
    - LLM integration support
    - Enhanced error handling
    - Performance metrics
    - Validation
    - Domain-aware matching logic
    
    **Features:**
    - Support for multiple input formats (manifest/recipe, ID, URL)
    - Domain auto-detection or explicit domain override
    - Advanced filtering options
    - LLM-powered matching capabilities
    - Real-time performance tracking
    - Detailed validation results
    - Unique facility IDs in match results
    """,
)
@api_endpoint(
    success_message="Matching completed successfully",
    include_metrics=True,
    track_llm=True,
)
@validate_request(MatchRequest)
@track_performance("enhanced_matching")
@llm_endpoint(
    default_provider="anthropic", default_model="claude-sonnet-4-5", track_costs=True
)
async def match_requirements_to_capabilities(
    request: MatchRequest,
    http_request: Request,
    storage_service: StorageService = Depends(get_storage_service),
    viewer: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> dict[str, Any]:
    """
    Enhanced matching endpoint with standardized patterns.

    Args:
        request: Enhanced match request with standardized fields
        http_request: HTTP request object for tracking
        matching_service: Matching service dependency
        storage_service: Storage service dependency

    Returns:
        Enhanced match response with data
    """
    request_id = getattr(http_request.state, "request_id", None)
    start_time = datetime.now()

    # Resolved only when okh_id / okh_url / nested BOM paths need it — avoids blocking
    # every match request on OKHService (storage connect + GenerationEngine init).
    okh_service: Optional[OKHService] = None
    matching_service: Optional[MatchingService] = None

    async def _ensure_okh_service() -> OKHService:
        nonlocal okh_service
        if okh_service is None:
            okh_service = await OKHService.get_instance()
        return okh_service

    async def _ensure_matching_service() -> MatchingService:
        nonlocal matching_service
        if matching_service is None:
            logger.info(
                "Resolving matching service lazily inside endpoint",
                extra={"request_id": request_id},
            )
            matching_service = await get_matching_service()
        return matching_service

    try:
        # 1. Detect domain from request
        domain = await _detect_domain_from_request(request)
        logger.info(
            f"Detected domain: {domain}",
            extra={"request_id": request_id, "domain": domain},
        )

        # 2. Extract requirements based on domain
        if domain == "manufacturing":
            if not request.okh_manifest and (
                request.okh_id is not None or request.okh_url is not None
            ):
                await _ensure_okh_service()
            # Extract OKH manifest
            okh_manifest = await _extract_okh_manifest(
                request,
                okh_service,
                storage_service,
                request_id,
                user=viewer,
            )

            if not okh_manifest:
                # This should only happen if _extract_okh_manifest returns None
                # which means none of okh_manifest, okh_id, or okh_url were provided
                # (or okh_id/okh_url were provided but the resource wasn't found -
                #  those cases now raise 404 in _extract_okh_manifest)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Must provide either okh_manifest, okh_id, or okh_url",
                )

            # Re-detect domain from manifest content — an OKH-format file may
            # represent a cooking recipe even when submitted via okh_url.
            manifest_domain = _detect_domain_from_manifest(okh_manifest)
            if manifest_domain == "cooking":
                logger.info(
                    "Re-detected domain as cooking from OKH manifest content; "
                    "routing to cooking match path",
                    extra={"request_id": request_id},
                )
                domain = "cooking"
                # CookingExtractor handles OKH-format dicts natively
                requirements_data = okh_manifest.to_dict()
            else:
                requirements_data = okh_manifest
        elif domain == "cooking":
            # Extract recipe
            recipe = await _extract_recipe(request, storage_service, request_id)

            if not recipe:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Must provide either recipe, recipe_id, or recipe_url",
                )

            requirements_data = recipe
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported domain: {domain}",
            )

        required_processes: List[str] = []
        if domain == "manufacturing" and isinstance(requirements_data, OKHManifest):
            required_processes = _extract_required_processes_from_manifest(
                requirements_data
            )

        # 3. Get available facilities with filtering
        facilities = await _get_filtered_facilities(
            storage_service,
            request,
            request_id,
            domain=domain,
            okh_manifest=(
                requirements_data
                if isinstance(requirements_data, OKHManifest)
                else None
            ),
            viewer=await viewer_scope(viewer),
        )

        if domain == "manufacturing" and required_processes and facilities:
            facilities = _prefilter_facilities_by_required_processes(
                facilities=facilities,
                required_processes=required_processes,
                request_id=request_id,
                max_candidates=request.max_candidate_facilities,
            )

        if not facilities:
            logger.warning(
                f"No facilities found matching criteria",
                extra={
                    "request_id": request_id,
                    "domain": domain,
                    "filters": {
                        "access_type": request.access_type,
                        "facility_status": request.facility_status,
                        "location": request.location,
                    },
                },
            )

        # 4. Determine depth (default to 0 for single-level matching)
        max_depth = request.max_depth if request.max_depth is not None else 0

        # 5. Optional auto-detection for manufacturing domain
        if (
            request.auto_detect_depth
            and max_depth == 0
            and domain == "manufacturing"
            and isinstance(requirements_data, OKHManifest)
        ):
            if _has_nested_components(requirements_data):
                max_depth = MAX_DEPTH  # Use configured default depth for auto-detection
                logger.info(
                    f"Auto-detected nested components, using max_depth={MAX_DEPTH}",
                    extra={"request_id": request_id, "max_depth": MAX_DEPTH},
                )

        # 6. Route to appropriate matching method based on depth
        if max_depth > 0 and domain == "manufacturing":
            # Nested matching (manufacturing domain only for now)
            if not isinstance(requirements_data, OKHManifest):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Nested matching requires OKH manifest for manufacturing domain",
                )

            nested_okh = await _ensure_okh_service()
            svc = await _ensure_matching_service()
            solutions = await svc.match_with_nested_components(
                okh_manifest=requirements_data,
                facilities=facilities,
                max_depth=max_depth,
                domain=domain,
                okh_service=nested_okh,
                largest_part=_part_size(request.largest_part),
            )
            # Some tests/mocks return a single object; normalize for robustness.
            if not isinstance(solutions, (set, list, tuple)):
                solutions = {solutions} if solutions else set()

            # Pick the best-scoring solution for response formatting
            best_solution = max(solutions, key=lambda s: s.score) if solutions else None

            # Format nested response
            processing_time = (datetime.now() - start_time).total_seconds()
            response_data = await _format_nested_response(
                best_solution,
                request,
                request_id,
                processing_time,
                storage_service,
                required_processes=required_processes,
                created_by=owner_of(viewer),
            )

            total_trees = sum(len(s.all_trees) for s in solutions)
            logger.info(
                f"Nested matching completed: {total_trees} trees across {len(solutions)} solution(s)",
                extra={
                    "request_id": request_id,
                    "trees_count": total_trees,
                    "solution_count": len(solutions),
                    "max_depth": max_depth,
                    "processing_time": processing_time,
                },
            )

            return response_data
        else:
            # Single-level matching (existing logic)
            svc = await _ensure_matching_service()
            matching_results = await _perform_enhanced_matching(
                svc,
                requirements_data,
                facilities,
                request,
                request_id,
                domain=domain,
                # Facilities the caller sent are theirs already, but network_filter
                # overrides them.
                viewer=(
                    await viewer_scope(viewer)
                    if request.okw_facilities is None or request.network_filter
                    else None
                ),
            )

            # Process and format results
            solutions = await _process_matching_results(
                matching_results, request, request_id, domain=domain
            )

            # Calculate processing metrics
            processing_time = (datetime.now() - start_time).total_seconds()

            # Create enhanced response
            validation_results = await _validate_results(solutions, request_id)
            # Convert ValidationResult objects to dicts for JSON serialization
            validation_results_dicts = [
                result.model_dump() if hasattr(result, "model_dump") else result
                for result in validation_results
            ]

            response_data = {
                "solutions": solutions,
                "total_solutions": len(solutions),
                "matching_mode": MATCH_MODE_SINGLE_LEVEL,
                "processing_time": processing_time,
                "matching_metrics": {
                    "direct_matches": len(
                        [
                            s
                            for s in solutions
                            if s.get("tree", {}).get("match_type") == "direct"
                        ]
                    ),
                    "heuristic_matches": len(
                        [
                            s
                            for s in solutions
                            if s.get("tree", {}).get("match_type") == "heuristic"
                        ]
                    ),
                    "nlp_matches": len(
                        [
                            s
                            for s in solutions
                            if s.get("tree", {}).get("match_type") == "nlp"
                        ]
                    ),
                    "llm_matches": len(
                        [
                            s
                            for s in solutions
                            if s.get("tree", {}).get("match_type") == "llm"
                        ]
                    ),
                },
                "validation_results": validation_results_dicts,
            }

            matched_processes = _collect_matched_processes_from_solutions(solutions)
            composite_applied = any(bool(s.get("is_composite")) for s in solutions)
            summary_warnings: List[str] = []
            if request.allow_facility_combinations and not composite_applied:
                summary_warnings.append(
                    "Facility-combination mode was requested but no composite solution was returned."
                )
            match_summary, coverage_gaps = _build_match_summary(
                required_processes=required_processes,
                matched_processes=matched_processes,
                solution_count=len(solutions),
                matching_mode=MATCH_MODE_SINGLE_LEVEL,
                request=request,
                composite_applied=composite_applied,
                warnings=summary_warnings,
            )
            response_data["match_summary"] = match_summary
            response_data["coverage_gaps"] = coverage_gaps
            response_data["match_summary_text"] = render_match_summary(match_summary)
            suggestions, suggestion_codes = _build_match_suggestions(
                request=request,
                match_summary=match_summary,
                coverage_gaps=coverage_gaps,
                solution_count=len(solutions),
                facility_count=len(facilities),
            )
            response_data["suggestions"] = suggestions
            response_data["suggestion_codes"] = suggestion_codes

            _GEO_KEYS = {"country", "region", "city"}
            applied_filters = {
                k: v
                for k, v in {
                    "access_type": request.access_type,
                    "facility_status": request.facility_status,
                    "location": request.location,
                    "okw_ids": (
                        sorted({str(i) for i in request.okw_ids})
                        if request.okw_ids
                        else None
                    ),
                }.items()
                if v is not None
            }
            applied_filters.update(
                {k: v for k, v in (request.okw_filters or {}).items() if k in _GEO_KEYS}
            )
            response_data["applied_filters"] = applied_filters

            optional_human_summary = _build_optional_human_summary(
                request=request,
                match_summary=match_summary,
                coverage_gaps=coverage_gaps,
                solutions=solutions,
            )
            if optional_human_summary:
                response_data["human_summary"] = optional_human_summary
            logger.info(
                "Match summary generated",
                extra={
                    "request_id": request_id,
                    "matching_mode": MATCH_MODE_SINGLE_LEVEL,
                    "solution_count": len(solutions),
                    "coverage_ratio": match_summary.get("coverage_ratio"),
                    "coverage_gaps": coverage_gaps,
                    "facility_combination_applied": composite_applied,
                },
            )

            logger.info(
                f"Enhanced matching completed: {len(solutions)} solutions found",
                extra={
                    "request_id": request_id,
                    "solutions_count": len(solutions),
                    "processing_time": processing_time,
                    "llm_used": request.use_llm,
                },
            )

            return response_data

    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error in enhanced matching: {str(e)}",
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


# Validation endpoint (enhanced version)
@router.post(
    "/validate",
    response_model=ValidationResult,
    summary="Validate Supply Tree",
    description="""
    Validate a supply tree with domain-aware validation
    
    Validates a supply tree against domain-specific validation rules
    based on the specified quality level. The validation framework provides:
    
    - **Hobby Level**: Relaxed validation for personal projects
    - **Professional Level**: Standard validation for commercial use  
    - **Medical Level**: Strict validation for medical device manufacturing
    
    Returns detailed validation results including errors, warnings, and
    completeness scoring for the supply tree workflow.
    """,
)
@api_endpoint(success_message="Validation completed successfully", include_metrics=True)
@track_performance("supply_tree_validation")
async def validate_match(
    request: ValidateMatchRequest,
    quality_level: Optional[str] = Query(
        "professional", description="Quality level: hobby, professional, or medical"
    ),
    strict_mode: Optional[bool] = Query(
        False, description="Enable strict validation mode"
    ),
    matching_service: MatchingService = Depends(get_matching_service),
    okh_service: OKHService = Depends(get_okh_service),
    http_request: Request = None,
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> ValidationResult:
    """Enhanced validation endpoint with standardized patterns."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        logger.info(
            "Validating supply tree",
            extra={
                "okh_id": str(request.okh_id),
                "supply_tree_id": str(request.supply_tree_id),
                "quality_level": quality_level,
                "strict_mode": strict_mode,
                "request_id": request_id,
            },
        )

        # Load via OKHService.get(), not the raw storage handler (#505).
        #
        # okh_handler.load() built a fixed `{domain}/{id}.json` storage key,
        # which okh_service.create() never wrote — it names files
        # `okh/{slug}-{id8}-okh.json`. So this 500'd for every manifest
        # created through the normal API, on every manifest id, always.
        # get() finds the same file okh_service.create() actually wrote by
        # scanning for a matching `id` field rather than guessing a filename,
        # which is also the path GET /api/okh/{id} and every other
        # OKH-reading route already uses.
        okh_manifest = await okh_service.get(request.okh_id)

        if not okh_manifest:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKH manifest {request.okh_id} not found",
            )

        # A private design must not leave the instance. 404 rather than 403 so
        # the response does not confirm the id exists — the same check
        # GET /api/okh/{id} applies (#486, same shape as #503/#504).
        if not await can_read(okh_service, request.okh_id, user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"OKH manifest {request.okh_id} not found",
            )

        # Get domain from OKH manifest or default to manufacturing
        domain = "manufacturing"  # Default, could be detected from manifest

        # Get domain validator from registry.
        #
        # `DomainRegistry.is_domain_registered` does not exist and never has —
        # verified: it is called nowhere else in this codebase, and the class
        # has no such method. So this branch AttributeError'd on every call
        # that reached it, meaning this route has never once returned a
        # successful validation (#505). `list_domains()` is the real
        # membership check; `get_domain_services` below already raises
        # ValueError on an unregistered domain, which is what this restates
        # as a 400 rather than letting it fall through to a bare 500 in the
        # `except Exception` below.
        if domain not in DomainRegistry.list_domains(include_disabled=True):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Domain {domain} is not registered",
            )

        # The real async validator, not DomainRegistry.get_domain_services()'s
        # (#507).
        #
        # DomainRegistry.register_domain() unconditionally wraps any new-style
        # `Validator` (validation/engine.py) in `ValidatorAdapter`, which
        # exposes only a synchronous `validate(requirement, capability)`
        # interface — and that adapter's sync `validate()` itself raises
        # RuntimeError the moment it is called from a running event loop,
        # which this route always is. So the registry path cannot produce a
        # working async validator here no matter what gets registered into
        # it. Verified: every register_domain() call site in this codebase
        # (main.py, okw_service.py, matching_service.py, cli/base.py — six
        # in total) registers the same legacy sync Compat stub, so this is a
        # systemic gap in the registry's validator-wrapping design, not a
        # one-off mistake — worth its own audit, filed separately.
        #
        # ManufacturingOKHValidator (the real implementation this route
        # actually needs — it does field/quality/TSDC/process validation
        # against the manifest) already implements the exact interface this
        # route calls: `async def validate(data, context) -> ValidationResult`.
        # Using it directly, exactly as okh_orchestrator.py already
        # instantiates its own validator directly rather than going through
        # the registry, sidesteps the broken adapter path entirely.
        if domain == "manufacturing":
            from ...domains.manufacturing.validation.okh_validator import (
                ManufacturingOKHValidator,
            )

            validator = ManufacturingOKHValidator()
        else:
            # Unreachable today: `domain` is hardcoded to "manufacturing"
            # above. Guarding explicitly rather than falling through to the
            # registry's broken Compat stub, so that if domain detection is
            # ever added here, an unimplemented domain fails loudly with a
            # clear message instead of silently "validating" via a stub that
            # always returns True regardless of input.
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=(
                    f"No real validator is wired up for domain '{domain}' yet "
                    "— only 'manufacturing' has one (#507)."
                ),
            )

        # Create validation context
        from src.core.validation.context import ValidationContext

        context = ValidationContext(
            name=f"match_validation_{request.okh_id}",
            domain=domain,
            quality_level=quality_level or "professional",
            strict_mode=strict_mode,
        )

        # Validate OKH manifest
        okh_validation = await validator.validate(okh_manifest, context)

        # Validate supply tree structure and compatibility
        supply_tree_errors = []
        supply_tree_warnings = []
        supply_tree_suggestions = []

        # Note: Currently validates only the OKH manifest.
        # Future enhancement: Load actual supply tree from storage if available and validate it.
        # This would provide more comprehensive validation including supply tree structure validation.

        # Convert validation result to API format.
        #
        # `ErrorCode` is a small, closed, API-level vocabulary (auth/resource/
        # service errors) — it is not meant to hold the ~20 specific,
        # snake_case codes the manufacturing validator emits
        # (`required_field_missing`, `pcb_fields_missing`, ...), which
        # describe domain-specific validation detail, not HTTP-API-level error
        # categories. `ErrorCode(error.code)` assumed every validator code was
        # already a member of this enum, which none of them are — verified
        # live: the first real validation run raised
        # `ValueError: 'required_field_missing' is not a valid ErrorCode`
        # (#507). Falls back to VALIDATION_ERROR for any code that is not a
        # recognized member, same as the existing None fallback just below —
        # the specific problem is still fully described in `message`, which
        # each validator error already sets to a human-readable sentence.
        from src.core.api.models.base import ErrorCode, ErrorDetail

        def _api_error_code(raw_code: Any) -> ErrorCode:
            if isinstance(raw_code, ErrorCode):
                return raw_code
            if isinstance(raw_code, str):
                try:
                    return ErrorCode(raw_code)
                except ValueError:
                    return ErrorCode.VALIDATION_ERROR
            return ErrorCode.VALIDATION_ERROR

        all_errors = [
            ErrorDetail(
                message=error.message,
                field=error.field,
                code=_api_error_code(error.code),
            )
            for error in okh_validation.errors
        ] + [
            (
                ErrorDetail(message=err, code=ErrorCode.VALIDATION_ERROR)
                if isinstance(err, str)
                else err
            )
            for err in supply_tree_errors
        ]
        all_warnings = [
            warning.message for warning in okh_validation.warnings
        ] + supply_tree_warnings
        all_suggestions = (
            supply_tree_suggestions  # Could add suggestions from validation
        )

        # Calculate validation score
        okh_score = (
            okh_validation.metadata.get("completeness_score", 1.0)
            if okh_validation.valid
            else 0.0
        )
        # Note: Supply tree validation not yet implemented. Using default score of 1.0.
        # Future enhancement: Calculate actual score from supply tree validation results.
        supply_tree_score = 1.0
        validation_score = (okh_score + supply_tree_score) / 2.0

        # Apply strict mode: treat warnings as errors
        if strict_mode and all_warnings:
            # Convert warnings to errors in strict mode
            from src.core.api.models.base import ErrorCode

            all_errors.extend(
                [
                    (
                        ErrorDetail(message=w, code=ErrorCode.VALIDATION_ERROR)
                        if isinstance(w, str)
                        else w
                    )
                    for w in all_warnings
                ]
            )
            all_warnings = []
            # Reduce score if there were warnings
            validation_score *= 0.9

        is_valid = len(all_errors) == 0 and okh_validation.valid

        return ValidationResult(
            is_valid=is_valid,
            score=validation_score,
            errors=all_errors,
            warnings=all_warnings,
            suggestions=all_suggestions,
            metadata={
                "okh_id": str(request.okh_id),
                "supply_tree_id": str(request.supply_tree_id),
                "validation_criteria": request.validation_criteria,
                "quality_level": quality_level,
                "strict_mode": strict_mode,
                "okh_validation_score": okh_score,
                "supply_tree_validation_score": supply_tree_score,
            },
        )
    except HTTPException:
        # Re-raise HTTP exceptions (like 404)
        raise
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            "Error validating match",
            extra={
                "okh_id": str(request.okh_id),
                "supply_tree_id": str(request.supply_tree_id),
                "error": str(e),
                "request_id": request_id,
            },
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


# File upload endpoint (enhanced version)
@router.post(
    "/upload",
    summary="Match from File Upload",
    description="""
    Match requirements to capabilities using an uploaded OKH file.
    
    This endpoint accepts a file upload (YAML or JSON) containing an OKH manifest
    and returns matching supply trees based on the requirements in the file.
    
    **Features:**
    - Support for YAML and JSON file formats
    - Advanced filtering options
    - Enhanced error handling
    - Performance metrics
    """,
)
@api_endpoint(
    success_message="File upload matching completed successfully", include_metrics=True
)
@track_performance("file_upload_matching")
async def match_requirements_from_file(
    okh_file: UploadFile = File(..., description="OKH file (YAML or JSON)"),
    access_type: Optional[str] = Form(None, description="Filter by access type"),
    facility_status: Optional[str] = Form(
        None, description="Filter by facility status"
    ),
    location: Optional[str] = Form(None, description="Filter by location"),
    capabilities: Optional[str] = Form(
        None, description="Comma-separated list of required capabilities"
    ),
    materials: Optional[str] = Form(
        None, description="Comma-separated list of required materials"
    ),
    largest_part: Optional[str] = Form(
        None,
        description="JSON, as in POST /api/match: "
        '{"length": 12, "width": 12, "unit": "in"}',
    ),
    matching_service: MatchingService = Depends(get_matching_service),
    storage_service: StorageService = Depends(get_storage_service),
    okh_service: OKHService = Depends(get_okh_service),
    http_request: Request = None,
    user: Optional[AuthenticatedUser] = Depends(require_write),
) -> dict[str, Any]:
    """Enhanced file upload matching endpoint.

    Requires write permission: this stores the uploaded OKH manifest
    (`okh_handler.save(okh_manifest)`, below) before matching against it, so
    it is a write wearing a matching-request shape (#486).
    """
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )
    start_time = datetime.now()

    try:
        # Validate file type
        if not okh_file.filename:
            raise HTTPException(status_code=400, detail=ERROR_NO_FILE_PROVIDED)

        file_extension = okh_file.filename.lower().split(".")[-1]
        if file_extension not in ["yaml", "yml", "json"]:
            raise HTTPException(
                status_code=400,
                detail=ERROR_UNSUPPORTED_YAML_JSON_FILE,
            )

        # Before the design is stored: a bad size must not leave one behind.
        try:
            part = (
                LargestPart.model_validate_json(largest_part) if largest_part else None
            )
        except ValidationError as e:
            raise HTTPException(
                status_code=422, detail=f"Invalid largest_part: {e.errors()[0]['msg']}"
            )

        # Read and parse the file content
        content = await okh_file.read()
        content_str = content.decode("utf-8")

        try:
            if file_extension == "json":
                okh_data = json.loads(content_str)
            else:  # yaml or yml
                okh_data = yaml.safe_load(content_str)
        except (json.JSONDecodeError, yaml.YAMLError) as e:
            raise HTTPException(
                status_code=400, detail=format_invalid_file_format_detail(e)
            )

        # Convert to OKHManifest
        try:
            okh_manifest = OKHManifest.from_dict(okh_data)
        except Exception as e:
            raise HTTPException(
                status_code=400, detail=f"Invalid OKH manifest: {str(e)}"
            )

        # Build OKW filters from form data
        okw_filters = {}
        if access_type:
            okw_filters["access_type"] = access_type
        if facility_status:
            okw_filters["facility_status"] = facility_status
        if location:
            okw_filters["location"] = location
        if capabilities:
            okw_filters["capabilities"] = [
                cap.strip() for cap in capabilities.split(",")
            ]
        if materials:
            okw_filters["materials"] = [mat.strip() for mat in materials.split(",")]

        # Store the OKH manifest
        okh_handler = await storage_service.get_domain_handler("okh")
        await okh_handler.save(okh_manifest)

        # Only facilities the caller may see: this used to read every object in
        # the store, private facilities included.
        candidates = await resolve_match_facilities(
            effective_source="storage", viewer=await viewer_scope(user)
        )
        okw_facilities = [f for f in candidates if _matches_filters(f, okw_filters)]

        # Find matches (domain will be auto-detected from manifest/facilities)
        solutions = await matching_service.find_matches_with_manifest(
            okh_manifest, okw_facilities, largest_part=_part_size(part)
        )
        # Convert Set to List for iteration
        solutions = list(solutions)

        # Serialize simplified SupplyTree results
        results = []
        for solution in solutions:
            # Use the simplified to_dict method from SupplyTreeSolution
            results.append(solution.to_dict())

        # Calculate processing time
        processing_time = (datetime.now() - start_time).total_seconds()

        # A plain dict: @api_endpoint builds the envelope, exactly as it does
        # for the other branches here. Returning the envelope object instead
        # made this route 500 for every caller (#439's defect, third instance;
        # found by tests/parity/test_envelope_return_ratchet.py on its first
        # run).
        return {
            "solutions": results,
            "total_solutions": len(results),
            "processing_time": processing_time,
            "matching_metrics": {
                "direct_matches": len(results),
                "heuristic_matches": 0,
                "nlp_matches": 0,
                "llm_matches": 0,
            },
            "validation_results": [],
        }

    except HTTPException:
        raise
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(f"Error in file upload matching: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


# Reverse matching: designs a facility can produce
@router.post(
    "/facility",
    status_code=status.HTTP_200_OK,
    response_model=FacilityDesignsResponse,
    summary="Reverse Match (Designs a Facility Can Produce)",
    description="""
    Reverse matching: given an OKW facility, return the OKH designs it can produce.

    This is the inverse of `POST /api/match` (which finds facilities for a design).
    It evaluates every design in the catalog against the single target facility
    using the same matching logic, and returns the designs the facility can make,
    ranked by confidence.

    **Body:**
    - `okw_id` (required): the facility to find producible designs for
    - `min_confidence` (default 0.1): minimum solution score to report a design
    - `max_results` (default 10): cap on the number of designs returned
    - `domain` (optional): explicit domain override
    """,
)
@api_endpoint(
    success_message="Reverse matching completed successfully", include_metrics=True
)
@track_performance("reverse_facility_matching")
async def match_designs_for_facility(
    request: FacilityMatchRequest,
    http_request: Request,
    matching_service: MatchingService = Depends(get_matching_service),
    okh_service: OKHService = Depends(get_okh_service),
    okw_service: OKWService = Depends(get_okw_service),
    user: Optional[AuthenticatedUser] = Depends(get_viewer),
) -> dict[str, Any]:
    """Return the designs a given facility can produce, ranked by confidence."""
    request_id = getattr(http_request.state, "request_id", None)
    start_time = datetime.now()

    try:
        facility = await okw_service.get(request.okw_id)
        # A facility the caller may not read must not be reverse-matchable
        # either: the answer would confirm it exists and describe what it can
        # make (#503). Deliberately the same check as GET /api/okw/{id} — a
        # reverse match should not be harder than reading the record. 404
        # rather than 403, so the response does not confirm the id.
        if facility is None or not await can_read(okw_service, request.okw_id, user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Facility {request.okw_id} not found",
            )

        # Load the full design catalog (list yields minimal manifests; the matcher
        # needs full manifests to extract process requirements, so re-load each).
        manifests: List[OKHManifest] = []
        page = 1
        page_size = 200
        scope = await viewer_scope(user)
        while True:
            summaries, _ = await okh_service.list(
                page=page, page_size=page_size, viewer=scope
            )
            if not summaries:
                break
            for summary in summaries:
                full = await okh_service.get(summary.id)
                if full is not None:
                    manifests.append(full)
            if len(summaries) < page_size:
                break
            page += 1

        designs = await matching_service.find_designs_for_facility(
            facility=facility,
            manifests=manifests,
            min_confidence=(
                request.min_confidence if request.min_confidence is not None else 0.1
            ),
            max_results=request.max_results,
            explicit_domain=request.domain,
        )

        processing_time = (datetime.now() - start_time).total_seconds()
        # Return the plain data payload; @api_endpoint wraps it in the standard
        # success envelope (matching the main POST /api/match handler).
        return {
            "okw_id": str(request.okw_id),
            "facility_name": getattr(facility, "name", None),
            "designs": designs,
            "total_designs": len(designs),
            "designs_considered": len(manifests),
            "processing_time": processing_time,
        }

    except HTTPException:
        raise
    except Exception as e:
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(f"Error in reverse facility matching: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


# Domains endpoints (enhanced version)
@router.get(
    "/domains",
    response_model=PaginatedResponse,
    summary="List Available Domains",
    description="""
    Get a paginated list of available matching domains.
    
    **Features:**
    - Paginated results
    - Sorting and filtering
    - Domain health information
    - Performance metrics
    """,
)
@api_endpoint(success_message="Domains retrieved successfully", include_metrics=True)
@paginated_response(default_page_size=20, max_page_size=100)
async def list_domains(
    pagination: PaginationParams = Depends(), http_request: Request = None
) -> PaginatedResponse:
    """Enhanced domain listing with pagination and metrics."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        # Get registered domains
        # Use get_all_metadata() directly to ensure consistency (avoids KeyError if list_domains() and get_all_metadata() are out of sync)
        metadata = DomainRegistry.get_all_metadata()
        domains = list(metadata.keys())  # Get domain names from metadata dict

        # Convert to list format
        domain_list = []
        for domain_name in domains:
            domain_metadata = metadata[domain_name]
            domain_list.append(
                {
                    "id": domain_name,
                    "name": domain_metadata.display_name,
                    "description": domain_metadata.description,
                    "status": domain_metadata.status.value,
                    "version": domain_metadata.version,
                    "supported_input_types": list(
                        domain_metadata.supported_input_types
                    ),
                    "supported_output_types": list(
                        domain_metadata.supported_output_types
                    ),
                    "documentation_url": domain_metadata.documentation_url,
                    "maintainer": domain_metadata.maintainer,
                }
            )

        # Apply pagination
        total_items = len(domain_list)
        start_idx = (pagination.page - 1) * pagination.page_size
        end_idx = start_idx + pagination.page_size
        paginated_domains = domain_list[start_idx:end_idx]

        # Create pagination info
        total_pages = (
            (total_items + pagination.page_size - 1) // pagination.page_size
            if total_items > 0
            else 0
        )

        # Create proper PaginatedResponse (not wrapped in create_success_response)
        from ..models.base import APIStatus, PaginationInfo

        pagination_info = PaginationInfo(
            page=pagination.page,
            page_size=pagination.page_size,
            total_items=total_items,
            total_pages=total_pages,
            has_next=pagination.page < total_pages,
            has_previous=pagination.page > 1,
        )

        return PaginatedResponse(
            status=APIStatus.SUCCESS,
            message="Domains listed successfully",
            pagination=pagination_info,
            items=paginated_domains,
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
            f"Error listing domains: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.get(
    "/domains/{domain_name}",
    summary="Get Domain Information",
    description="Get detailed information about a specific domain",
)
@api_endpoint(
    success_message="Domain information retrieved successfully", include_metrics=True
)
async def get_domain_info(
    domain_name: str, http_request: Request = None
) -> SuccessResponse:
    """Enhanced domain info endpoint."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        if domain_name not in DomainRegistry.list_domains():
            raise HTTPException(
                status_code=404, detail=f"Domain '{domain_name}' not found"
            )

        metadata = DomainRegistry.get_domain_metadata(domain_name)
        supported_types = DomainRegistry.get_supported_types(domain_name)

        return create_success_response(
            message="Domain information retrieved successfully",
            data={
                "name": domain_name,
                "display_name": metadata.display_name,
                "description": metadata.description,
                "version": metadata.version,
                "status": metadata.status.value,
                "supported_input_types": list(metadata.supported_input_types),
                "supported_output_types": list(metadata.supported_output_types),
                "documentation_url": metadata.documentation_url,
                "maintainer": metadata.maintainer,
                "type_mappings": supported_types,
            },
            request_id=None,
        )
    except HTTPException:
        raise
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(f"Error getting domain info for {domain_name}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.get(
    "/domains/{domain_name}/health",
    summary="Get Domain Health",
    description="Get health status for a specific domain",
)
@api_endpoint(
    success_message="Domain health retrieved successfully", include_metrics=True
)
async def get_domain_health(
    domain_name: str, http_request: Request = None
) -> dict[str, Any]:
    """Enhanced domain health endpoint."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        if domain_name not in DomainRegistry.list_domains():
            raise HTTPException(
                status_code=404, detail=f"Domain '{domain_name}' not found"
            )

        # Get domain services
        domain_services = DomainRegistry.get_domain_services(domain_name)

        # Basic health check
        health_status = {
            "domain": domain_name,
            "status": "healthy",
            "components": {
                "extractor": {
                    "type": type(domain_services.extractor).__name__,
                    "status": "available",
                },
                "matcher": {
                    "type": type(domain_services.matcher).__name__,
                    "status": "available",
                },
                "validator": {
                    "type": type(domain_services.validator).__name__,
                    "status": "available",
                },
            },
        }

        if domain_services.orchestrator:
            health_status["components"]["orchestrator"] = {
                "type": type(domain_services.orchestrator).__name__,
                "status": "available",
            }

        return health_status
    except HTTPException:
        raise
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error getting domain health for {domain_name}: {e}", exc_info=True
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


@router.post(
    "/detect-domain",
    summary="Detect Domain from Input",
    description="Detect the appropriate domain from input data",
)
@api_endpoint(
    success_message="Domain detection completed successfully", include_metrics=True
)
@track_performance("domain_detection")
async def detect_domain_from_input(
    requirements_data: dict,
    capabilities_data: dict,
    http_request: Request = None,
) -> SuccessResponse:
    """Enhanced domain detection endpoint."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )

    try:
        # Create mock objects with the provided data
        class MockRequirements:
            def __init__(self, data):
                self.content = data
                self.domain = data.get("domain")
                self.type = data.get("type")

        class MockCapabilities:
            def __init__(self, data):
                self.content = data
                self.domain = data.get("domain")
                self.type = data.get("type")

        requirements = MockRequirements(requirements_data)
        capabilities = MockCapabilities(capabilities_data)

        # Detect domain
        detection_result = DomainDetector.detect_domain(requirements, capabilities)

        return create_success_response(
            message="Domain detection completed successfully",
            data={
                "detected_domain": detection_result.domain,
                "confidence": detection_result.confidence,
                "method": detection_result.method,
                "alternative_domains": detection_result.alternative_domains,
                "is_confident": detection_result.is_confident(),
            },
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
        logger.error(f"Error detecting domain: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


# Helper functions
def _part_size(stated: Optional[LargestPart]) -> Optional[PartSize]:
    return PartSize.parse(stated.model_dump()) if stated else None


def _has_nested_components(okh_manifest: OKHManifest) -> bool:
    """Check if OKH manifest has nested components"""
    # Check for nested components in sub_parts
    if okh_manifest.sub_parts and len(okh_manifest.sub_parts) > 0:
        # Check if any sub_parts have nested sub_parts
        for sub_part in okh_manifest.sub_parts:
            if isinstance(sub_part, dict) and sub_part.get("sub_parts"):
                return True
        return True

    # Check for external BOM with nested structure
    if okh_manifest.bom:
        # Could check BOM file for nested components
        # For now, return False (conservative - requires BOM loading)
        pass

    return False


def _extract_required_processes_from_manifest(okh_manifest: OKHManifest) -> List[str]:
    """Extract manufacturing process requirements from an OKH manifest."""
    try:
        domain_services = DomainRegistry.get_domain_services("manufacturing")
        extractor = domain_services.extractor
        extraction_result = extractor.extract_requirements(okh_manifest.to_dict())
        requirements = (
            extraction_result.data.content.get("process_requirements", [])
            if extraction_result.data and extraction_result.data.content
            else []
        )
        process_names: List[str] = []
        for req in requirements:
            if isinstance(req, dict):
                process_name = str(req.get("process_name", "")).strip()
            else:
                process_name = str(req).strip()
            if process_name:
                process_names.append(process_name)
        return process_names
    except Exception:
        return []


def _collect_matched_processes_from_solutions(solutions: List[dict]) -> List[str]:
    """Collect the processes the returned solutions actually satisfy.

    Reads each solution's ``explanation.requirement_matches`` — the matcher's own
    per-requirement verdict, and the same evidence the result cards show. It
    previously read ``tree.capabilities_used``, which is always empty, so every
    match reported zero coverage (see tests/unit/test_match_coverage_summary.py).

    Composite solutions still use their facilities' processes: a composite's
    coverage is the union across its members, not any one facility's verdict.
    """
    values: List[str] = []
    for solution in solutions:
        if solution.get("is_composite"):
            # Composite solution: collect manufacturing_processes from every
            # facility in the solution, not just the representative tree.
            for detail in solution.get("facility_details", []) or []:
                fac = detail.get("facility", {}) or {}
                for proc in fac.get("manufacturing_processes", []) or []:
                    proc_text = str(proc).strip()
                    if proc_text:
                        values.append(proc_text)
            continue

        explanation = solution.get("explanation") or {}
        for match in explanation.get("requirement_matches") or []:
            if not match or match.get("status") != "matched":
                continue
            # Keep both forms — the capability the facility offers and the value
            # the design asked for — so _processes_match can resolve whichever
            # one the taxonomy recognises.
            for field in ("matched_capability", "requirement_value"):
                text = str(match.get(field) or "").strip()
                if text:
                    values.append(text)
    return values


def _collect_matched_processes_from_trees(trees: List[Any]) -> List[str]:
    """Collect process-like capability names from nested tree models."""
    values: List[str] = []
    for tree in trees:
        capabilities = getattr(tree, "capabilities_used", []) or []
        for cap in capabilities:
            cap_text = str(cap).strip()
            if cap_text:
                values.append(cap_text)
    return values


def _taxonomy_id_for_process(process_str: str) -> Optional[str]:
    """Normalize a process string (plain text or Wikipedia URI) to a taxonomy canonical ID.

    Extracts the Wikipedia slug when a full URI is given (e.g.
    ``https://en.wikipedia.org/wiki/Fused_filament_fabrication`` → ``Fused_filament_fabrication``),
    then delegates to the process taxonomy.  Returns ``None`` when the string
    cannot be resolved to a known canonical ID.
    """
    s = process_str.strip()
    if not s:
        return None
    if "/wiki/" in s:
        s = s.split("/wiki/")[-1]
    try:
        return _process_taxonomy.normalize(s) or None
    except Exception:
        return None


def _processes_match(required: str, capability: str) -> bool:
    """Return True when *capability* satisfies *required*.

    Matching priority:
    1. Taxonomy-aware: normalize both sides; the capability covers the
       requirement when their canonical IDs are equal **or** the required
       canonical ID is an ancestor of the capability canonical ID.
    2. Substring fallback (case-insensitive, Wikipedia slug extracted):
       used when either side cannot be resolved by the taxonomy.
    """
    req_id = _taxonomy_id_for_process(required)
    cap_id = _taxonomy_id_for_process(capability)

    if req_id and cap_id:
        if req_id == cap_id:
            return True
        # cap_id covers req_id when req_id is an ancestor of cap_id
        # (e.g. "3d_printing" is ancestor of "3d_printing_fdm")
        try:
            if req_id in (_process_taxonomy.get_ancestors(cap_id) or []):
                return True
        except Exception:
            pass

    # Fallback: normalize Wikipedia URI slugs and do substring comparison
    def _slug(s: str) -> str:
        if "/wiki/" in s:
            s = s.split("/wiki/")[-1].replace("_", " ")
        return s.strip().lower()

    req_slug = _slug(required)
    cap_slug = _slug(capability)
    return bool(
        req_slug and cap_slug and (req_slug in cap_slug or cap_slug in req_slug)
    )


def _build_match_summary(
    required_processes: List[str],
    matched_processes: List[str],
    solution_count: int,
    matching_mode: str,
    request: MatchRequest,
    composite_applied: bool = False,
    warnings: Optional[List[str]] = None,
) -> tuple[Dict[str, Any], List[str]]:
    """Build structured match summary and coverage gaps.

    Fixes applied vs the original naïve substring comparison:
    - RC2: deduplicate *required_processes* so a process listed in both
      ``manufacturing_processes`` and ``manufacturing_specs.process_requirements``
      is not counted twice.
    - RC1: Wikipedia URI slugs in *matched_processes* (e.g. ``Laser_cutting``)
      are now correctly matched against plain-text requirements (``Laser Cutting``).
    - RC3: taxonomy hierarchy is respected — a facility that offers FDM printing
      (``3d_printing_fdm``) is considered to satisfy a ``3D Printing`` requirement
      because ``3d_printing`` is an ancestor of ``3d_printing_fdm``.
    """
    # RC2 — deduplicate while preserving order
    seen: set = set()
    unique_required: List[str] = []
    for p in required_processes:
        key = p.strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique_required.append(p)

    covered: List[str] = []
    uncovered: List[str] = []
    for process in unique_required:
        if not process.strip():
            continue
        if any(_processes_match(process, cap) for cap in matched_processes):
            covered.append(process)
        else:
            uncovered.append(process)

    required_count = len(unique_required)
    covered_count = len(covered)
    coverage_ratio = (covered_count / required_count) if required_count > 0 else 1.0

    unique_coverage_gaps: List[str] = []
    coverage_gap_counts: Dict[str, int] = {}
    for gap in uncovered:
        coverage_gap_counts[gap] = coverage_gap_counts.get(gap, 0) + 1
        if gap not in unique_coverage_gaps:
            unique_coverage_gaps.append(gap)

    summary = {
        "matching_mode": matching_mode,
        "solution_count": solution_count,
        "required_process_count": required_count,
        "covered_process_count": covered_count,
        "coverage_ratio": round(coverage_ratio, 3),
        "facility_combination_requested": bool(request.allow_facility_combinations),
        "facility_combination_applied": bool(composite_applied),
        "max_facilities_per_solution": request.max_facilities_per_solution,
        "return_alternative_solutions": bool(request.return_alternative_solutions),
        "combination_strategy": request.combination_strategy,
        "coverage_gap_counts": coverage_gap_counts,
        "warnings": warnings or [],
    }
    return summary, unique_coverage_gaps


def render_match_summary(match_summary: Dict[str, Any]) -> str:
    """Render a compact human-readable line from a structured match summary."""
    return (
        f"mode={match_summary.get('matching_mode')} "
        f"solutions={match_summary.get('solution_count')} "
        f"coverage={match_summary.get('covered_process_count')}/"
        f"{match_summary.get('required_process_count')} "
        f"({match_summary.get('coverage_ratio')}) "
        f"combinations_requested={match_summary.get('facility_combination_requested')} "
        f"combinations_applied={match_summary.get('facility_combination_applied')}"
    )


def _build_optional_human_summary(
    request: MatchRequest,
    match_summary: Dict[str, Any],
    coverage_gaps: List[str],
    solutions: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Return deterministic human summary only when explicitly requested."""
    if not getattr(request, "include_human_summary", False):
        return None
    return build_match_human_summary(
        match_summary=match_summary,
        coverage_gaps=coverage_gaps,
        solutions=solutions,
        summary_profile=getattr(request, "human_summary_profile", "balanced"),
    )


def _build_match_suggestions(
    request: MatchRequest,
    match_summary: Dict[str, Any],
    coverage_gaps: List[str],
    solution_count: int,
    facility_count: Optional[int] = None,
) -> tuple[List[str], List[str]]:
    """Build actionable, deterministic suggestions for API consumers."""
    suggestions: List[str] = []
    suggestion_codes: List[str] = []

    if facility_count is not None and facility_count == 0:
        suggestion_codes.append(MATCH_SUGGESTION_CODES["no_facilities_available"])
        suggestions.append(
            "No facilities were available for matching. Verify storage connectivity, or provide facilities directly via `okw_facilities`."
        )

    if solution_count == 0:
        suggestion_codes.append(MATCH_SUGGESTION_CODES["no_matching_solutions"])
        suggestions.append(
            "No matching solutions were found. Try relaxing filters (location/access/status) or lowering confidence thresholds."
        )

    if coverage_gaps:
        suggestion_codes.append(MATCH_SUGGESTION_CODES["coverage_gaps_detected"])
        gap_preview = ", ".join(str(g) for g in coverage_gaps[:3])
        extra = len(coverage_gaps) - 3
        suffix = f", +{extra} more" if extra > 0 else ""
        suggestions.append(
            f"Coverage gaps detected: {gap_preview}{suffix}. Add facilities supporting these processes or broaden the candidate pool."
        )

    requested = bool(match_summary.get("facility_combination_requested"))
    applied = bool(match_summary.get("facility_combination_applied"))
    if requested and not applied:
        suggestion_codes.append(MATCH_SUGGESTION_CODES["combination_not_applied"])
        suggestions.append(
            "Facility combinations were requested but not applied. Try increasing `max_facilities_per_solution` or adding more facility candidates."
        )
    elif coverage_gaps and not requested:
        suggestion_codes.append(MATCH_SUGGESTION_CODES["enable_facility_combinations"])
        suggestions.append(
            "Enable facility aggregation with `allow_facility_combinations=true` to improve aggregate process coverage."
        )

    # Keep output deterministic and compact.
    seen_codes = set()
    unique_codes: List[str] = []
    for code in suggestion_codes:
        if code not in seen_codes:
            unique_codes.append(code)
            seen_codes.add(code)

    seen = set()
    unique_suggestions: List[str] = []
    for item in suggestions:
        if item not in seen:
            unique_suggestions.append(item)
            seen.add(item)
    return unique_suggestions, unique_codes


async def _format_nested_response(
    solution,
    request: MatchRequest,
    request_id: Optional[str],
    processing_time: float,
    storage_service: Optional[StorageService] = None,
    required_processes: Optional[List[str]] = None,
    created_by: Optional[str] = None,
) -> dict:
    """Format nested matching response with optional tree filtering.

    ``created_by`` is passed down rather than resolved here: this is a plain
    helper, not a route, so it has no request to read a credential from.
    """
    # Apply tree filtering if any filters are specified
    filtered_trees = solution.all_trees if solution else []
    filters_applied = False

    # Check if any tree filters are specified
    # Note: min_confidence is used for solution-level filtering in single-level matching,
    # but we also apply it at tree-level for nested matching when specified
    has_tree_filters = any(
        [
            request.component_id,
            request.component_name,
            request.facility_id,
            request.facility_name,
            request.depth is not None,
            request.min_depth is not None,
            request.max_depth_filter is not None,
            not request.include_trees,  # include_trees=False is also a filter
        ]
    )

    # Apply min_confidence filter if specified (always apply for nested matching)
    apply_min_confidence = request.min_confidence is not None

    if solution and (has_tree_filters or apply_min_confidence):
        filters_applied = True
        filtered_trees = []

        for tree in solution.all_trees:
            # Apply component_id filter
            if request.component_id and tree.component_id != request.component_id:
                continue

            # Apply component_name filter
            if request.component_name and tree.component_name != request.component_name:
                continue

            # Apply facility_id filter (need to check if tree has facility_id field)
            if request.facility_id:
                # Check if tree has facility_id in metadata or as attribute
                tree_facility_id = getattr(tree, "facility_id", None)
                if not tree_facility_id and hasattr(tree, "metadata") and tree.metadata:
                    tree_facility_id = tree.metadata.get("facility_id")
                if (
                    tree_facility_id
                    and UUID(str(tree_facility_id)) != request.facility_id
                ):
                    continue

            # Apply facility_name filter
            if request.facility_name and tree.facility_name != request.facility_name:
                continue

            # Apply depth filters
            if request.depth is not None and tree.depth != request.depth:
                continue

            if request.min_depth is not None and tree.depth < request.min_depth:
                continue

            if (
                request.max_depth_filter is not None
                and tree.depth > request.max_depth_filter
            ):
                continue

            # Apply min_confidence filter (tree-level)
            if apply_min_confidence:
                if tree.confidence_score < request.min_confidence:
                    continue

            # Tree passed all filters
            filtered_trees.append(tree)

        logger.info(
            f"Applied tree filters: {len(filtered_trees)}/{len(solution.all_trees)} trees match",
            extra={
                "request_id": request_id,
                "original_count": len(solution.all_trees),
                "filtered_count": len(filtered_trees),
                "filters": {
                    "component_id": request.component_id,
                    "component_name": request.component_name,
                    "facility_id": (
                        str(request.facility_id) if request.facility_id else None
                    ),
                    "facility_name": request.facility_name,
                    "depth": request.depth,
                    "min_depth": request.min_depth,
                    "max_depth_filter": request.max_depth_filter,
                    "min_confidence": request.min_confidence,
                },
            },
        )

    # Create solution dict with filtered or original trees
    solution_dict = solution.to_dict() if solution else {}

    # Handle include_trees flag
    if not request.include_trees:
        # Return metadata only (counts, IDs) without full tree objects
        solution_dict["all_trees"] = []  # Remove full tree data
        solution_dict["tree_count"] = (
            len(filtered_trees)
            if filters_applied
            else len(solution.all_trees if solution else [])
        )
        solution_dict["tree_ids"] = [
            str(tree.id)
            for tree in (
                filtered_trees
                if filters_applied
                else (solution.all_trees if solution else [])
            )
        ]
        solution_dict["filtered"] = filters_applied
    else:
        # Include full tree data, but use filtered trees if filters were applied
        if filters_applied:
            # Create a new solution dict with filtered trees
            solution_dict["all_trees"] = [tree.to_dict() for tree in filtered_trees]
            solution_dict["tree_count"] = len(filtered_trees)
            solution_dict["original_tree_count"] = len(
                solution.all_trees if solution else []
            )
            solution_dict["filtered"] = True
        else:
            # Use original solution dict (already has all_trees)
            solution_dict["filtered"] = False

    response_data = {
        "solution": solution_dict,
        "matching_mode": MATCH_MODE_NESTED,
        "processing_time": processing_time,
    }

    if request.include_validation and solution and solution.validation_result:
        response_data["validation_result"] = solution.validation_result.to_dict()

    matched_processes = _collect_matched_processes_from_trees(filtered_trees)
    match_summary, coverage_gaps = _build_match_summary(
        required_processes=required_processes or [],
        matched_processes=matched_processes,
        solution_count=1 if solution else 0,
        matching_mode=MATCH_MODE_NESTED,
        request=request,
        composite_applied=False,
    )
    response_data["match_summary"] = match_summary
    response_data["coverage_gaps"] = coverage_gaps
    response_data["match_summary_text"] = render_match_summary(match_summary)
    suggestions, suggestion_codes = _build_match_suggestions(
        request=request,
        match_summary=match_summary,
        coverage_gaps=coverage_gaps,
        solution_count=1 if solution else 0,
    )
    response_data["suggestions"] = suggestions
    response_data["suggestion_codes"] = suggestion_codes
    optional_human_summary = _build_optional_human_summary(
        request=request,
        match_summary=match_summary,
        coverage_gaps=coverage_gaps,
        solutions=[
            {"tree": tree.to_dict() if hasattr(tree, "to_dict") else {}}
            for tree in (filtered_trees or [])
        ],
    )
    if optional_human_summary:
        response_data["human_summary"] = optional_human_summary

    # A plain dict, as the annotation says and as the single-level branch does.
    #
    # This used to return ``create_success_response(...)``. ``@api_endpoint``
    # passes a Pydantic model straight through instead of wrapping it, so the
    # envelope was never built and the route — annotated ``-> dict[str, Any]``,
    # which FastAPI uses as the response model when none is declared — failed
    # response validation and returned a bare 500 for every nested request
    # (#439). The whole payload was computed and then thrown away.
    return response_data


_COOKING_PROCESSES: frozenset = frozenset(
    {
        "bake",
        "boil",
        "blend",
        "broil",
        "chop",
        "dice",
        "fry",
        "grill",
        "knead",
        "marinate",
        "mince",
        "mix",
        "poach",
        "roast",
        "sauté",
        "saute",
        "simmer",
        "slice",
        "steam",
        "stir",
        "whisk",
    }
)

_COOKING_FUNCTION_KEYWORDS: tuple = (
    "recipe",
    "cook",
    "bake",
    "ingredient",
    "cuisine",
    "dish",
    "meal",
    "food",
)


def _detect_domain_from_manifest(okh_manifest: "OKHManifest") -> str:
    """Infer domain from an already-parsed OKHManifest.

    Priority order:
    1. Explicit ``domain`` field on the manifest.
    2. Strong manufacturing signals: any non-cooking ``manufacturing_processes``
       or a populated ``manufacturing_specs`` block → manufacturing wins
       immediately (prevents lab/automation hardware from being misclassified
       because their function text uses domain-overloaded words like "recipe").
    3. ``manufacturing_processes`` containing *only* known cooking terms.
    4. ``function`` text containing cooking keywords alongside OKH cooking
       indicator fields (``making_instructions`` or ``tool_list``).

    Returns ``"cooking"`` or ``"manufacturing"``.
    """
    # 1. Explicit domain field wins
    if getattr(okh_manifest, "domain", None) in ("cooking", "manufacturing"):
        return okh_manifest.domain  # type: ignore[return-value]

    processes = getattr(okh_manifest, "manufacturing_processes", []) or []

    # 2. Strong manufacturing signals override all heuristics.
    #    If the manifest has at least one process that is NOT a pure cooking
    #    verb, or has a manufacturing_specs block, it is manufacturing hardware.
    has_manufacturing_specs = bool(getattr(okh_manifest, "manufacturing_specs", None))
    has_non_cooking_process = any(
        isinstance(p, str) and p.strip().lower() not in _COOKING_PROCESSES
        for p in processes
    )
    if has_manufacturing_specs or (processes and has_non_cooking_process):
        return "manufacturing"

    # 3. All listed manufacturing_processes are cooking-specific
    if processes and all(
        isinstance(p, str) and p.strip().lower() in _COOKING_PROCESSES
        for p in processes
    ):
        return "cooking"

    # 4. Function text + OKH cooking indicators
    function_text = (getattr(okh_manifest, "function", "") or "").lower()
    has_cooking_function = any(kw in function_text for kw in _COOKING_FUNCTION_KEYWORDS)
    has_cooking_structure = bool(
        getattr(okh_manifest, "making_instructions", None)
        or getattr(okh_manifest, "tool_list", None)
    )
    if has_cooking_function and has_cooking_structure:
        return "cooking"

    return "manufacturing"


async def _detect_domain_from_request(request: MatchRequest) -> str:
    """Detect domain from request input"""
    # If domain is explicitly provided, use it
    if request.domain:
        return request.domain

    # Detect from input type
    if request.okh_id or request.okh_manifest or request.okh_url:
        return "manufacturing"
    elif request.recipe_id or request.recipe or request.recipe_url:
        return "cooking"
    else:
        # Default to manufacturing for backward compatibility
        return "manufacturing"


async def _extract_okh_manifest(
    request: MatchRequest,
    okh_service: Optional[OKHService],
    storage_service: StorageService,
    request_id: str,
    *,
    user: Optional[AuthenticatedUser],
) -> Optional[OKHManifest]:
    """Extract OKH manifest from request.

    ``user`` gates ``okh_id``: a design the caller may not read is not found.
    """
    try:
        # Debug logging to understand why okh_id might be None
        logger.info(
            f"Extracting OKH manifest from request",
            extra={
                "request_id": request_id,
                "has_okh_manifest": request.okh_manifest is not None,
                "has_okh_id": request.okh_id is not None,
                "okh_id_value": str(request.okh_id) if request.okh_id else None,
                "has_okh_url": request.okh_url is not None,
                "okh_url_value": request.okh_url,
            },
        )

        if request.okh_manifest:
            # If it's already an OKHManifest object, return it directly
            if isinstance(request.okh_manifest, OKHManifest):
                return request.okh_manifest
            # Otherwise, convert from dictionary
            return OKHManifest.from_dict(request.okh_manifest)
        elif request.okh_id:
            if okh_service is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="OKH service is required when loading by okh_id",
                )
            logger.info(
                f"Loading OKH manifest by ID: {request.okh_id}",
                extra={"request_id": request_id, "okh_id": str(request.okh_id)},
            )
            okh_manifest = await okh_service.get(str(request.okh_id))
            if okh_manifest is None or not await can_read(
                okh_service, request.okh_id, user
            ):
                logger.warning(
                    f"OKH manifest with ID {request.okh_id} not found in storage",
                    extra={"request_id": request_id, "okh_id": str(request.okh_id)},
                )
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"OKH manifest with ID {request.okh_id} not found in storage",
                )
            return okh_manifest
        elif request.okh_url:
            if okh_service is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="OKH service is required when loading by okh_url",
                )
            logger.info(
                f"Fetching OKH manifest from URL: {request.okh_url}",
                extra={"request_id": request_id, "okh_url": request.okh_url},
            )
            try:
                okh_manifest = await okh_service.fetch_from_url(request.okh_url)
                if okh_manifest is None:
                    logger.warning(
                        f"Failed to fetch OKH manifest from URL: {request.okh_url}",
                        extra={"request_id": request_id, "okh_url": request.okh_url},
                    )
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Failed to fetch OKH manifest from URL: {request.okh_url}",
                    )
                return okh_manifest
            except ValueError as e:
                # fetch_from_url raises ValueError if it fails
                logger.warning(
                    f"Error fetching OKH manifest from URL: {str(e)}",
                    extra={
                        "request_id": request_id,
                        "okh_url": request.okh_url,
                        "error": str(e),
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Failed to fetch OKH manifest from URL: {request.okh_url}. {str(e)}",
                )
            logger.info(
                f"Fetching OKH manifest from URL: {request.okh_url}",
                extra={"request_id": request_id, "okh_url": request.okh_url},
            )
            return await okh_service.fetch_from_url(request.okh_url)
        else:
            logger.warning(
                f"No OKH input provided (okh_manifest, okh_id, or okh_url)",
                extra={
                    "request_id": request_id,
                    "okh_manifest": request.okh_manifest,
                    "okh_id": request.okh_id,
                    "okh_url": request.okh_url,
                },
            )
            return None
    except HTTPException:
        # Re-raise HTTP exceptions (like 404) as-is - don't wrap them
        raise
    except Exception as e:
        # Use standardized error handler for other exceptions
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_400_BAD_REQUEST,
            request_id=request_id,
            suggestion="Please check the OKH manifest format and try again",
        )
        logger.error(
            f"Error extracting OKH manifest: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_response.model_dump(mode="json"),
        )


async def _extract_recipe(
    request: MatchRequest, storage_service: StorageService, request_id: str
) -> Optional[dict]:
    """Extract recipe from request."""
    try:
        if request.recipe:
            # Recipe is already provided as dict
            return request.recipe
        elif request.recipe_id:
            # Load recipe from storage by ID
            # For now, we'll need to search storage for the recipe
            # This is a simplified implementation - in production, you'd have a recipe service
            async for obj in storage_service.manager.list_objects():
                if "recipe" in obj["key"].lower():
                    try:
                        data = await storage_service.manager.get_object(obj["key"])
                        content = data.decode("utf-8")
                        recipe_data = json.loads(content)
                        # Check if this is the recipe we're looking for
                        # For now, we'll just return the first recipe found
                        # In production, you'd match by ID
                        return recipe_data
                    except Exception:
                        continue
            return None
        elif request.recipe_url:
            # Fetch recipe from URL
            import httpx

            async with httpx.AsyncClient() as client:
                response = await client.get(request.recipe_url)
                response.raise_for_status()
                return response.json()
        else:
            return None
    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_400_BAD_REQUEST,
            request_id=request_id,
            suggestion="Please check the recipe format and try again",
        )
        logger.error(
            f"Error extracting recipe: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_response.model_dump(mode="json"),
        )


def _extract_facility_process_names_for_prefilter(facility: Any) -> set[str]:
    """Best-effort process extraction for cheap candidate prefiltering."""
    if hasattr(facility, "to_dict"):
        raw = facility.to_dict()
    elif isinstance(facility, dict):
        raw = facility
    else:
        return set()

    capabilities = raw.get("capabilities") or []
    names: set[str] = set()
    for cap in capabilities:
        if isinstance(cap, dict):
            candidate = (
                cap.get("process_name")
                or cap.get("type")
                or cap.get("name")
                or cap.get("label")
            )
            if candidate and isinstance(candidate, str):
                names.add(candidate.strip().lower())
    return {n for n in names if n}


def _prefilter_facilities_by_required_processes(
    facilities: List[Any],
    required_processes: List[str],
    request_id: str,
    max_candidates: Optional[int],
) -> List[Any]:
    """Narrow facility pool by overlap with required processes before heavy matching."""
    if not facilities or not required_processes:
        return facilities

    normalized_required: set[str] = set()
    for p in required_processes:
        if not p:
            continue
        p_norm = str(p).strip().lower()
        if not p_norm:
            continue
        normalized_required.add(p_norm)
        canonical = _process_taxonomy.normalize(p_norm)
        if canonical:
            normalized_required.add(canonical)

    if not normalized_required:
        return facilities

    scored: List[tuple[int, Any]] = []
    for facility in facilities:
        process_names = _extract_facility_process_names_for_prefilter(facility)
        if not process_names:
            continue

        score = 0
        for req in normalized_required:
            for cap in process_names:
                if req == cap:
                    score += 2
                    continue
                req_c = _process_taxonomy.normalize(req)
                cap_c = _process_taxonomy.normalize(cap)
                if req_c and cap_c and _process_taxonomy.are_related(req_c, cap_c):
                    score += 1
        if score > 0:
            scored.append((score, facility))

    if not scored:
        # No facility advertises a required process (MoM has zero coverage for
        # soldering, assembly and drilling today), so fall back to the full pool
        # rather than returning nothing. The cap still applies: this path used to
        # return `facilities` unbounded, which was the one route by which a whole
        # network could reach heavy matching with no ceiling at all.
        fallback = facilities
        if max_candidates is not None:
            fallback = facilities[: max(1, int(max_candidates))]
        logger.info(
            "Requirement-aware prefilter found no overlap; keeping full facility pool",
            extra={
                "request_id": request_id,
                "required_process_count": len(normalized_required),
                "facility_count": len(facilities),
                "selected_candidates": len(fallback),
                "max_candidates": max_candidates,
            },
        )
        return fallback

    scored.sort(key=lambda item: item[0], reverse=True)
    trimmed = [facility for _, facility in scored]
    original_count = len(trimmed)
    if max_candidates is not None:
        trimmed = trimmed[: max(1, int(max_candidates))]

    logger.info(
        "Requirement-aware facility prefilter applied",
        extra={
            "request_id": request_id,
            "input_facilities": len(facilities),
            "overlap_candidates": original_count,
            "selected_candidates": len(trimmed),
            "max_candidates": max_candidates,
        },
    )
    return trimmed


async def _get_filtered_facilities(
    storage_service: StorageService,
    request: MatchRequest,
    request_id: str,
    domain: str = "manufacturing",
    okh_manifest: Optional[OKHManifest] = None,
    viewer: Optional[ViewerScope] = None,
) -> List[Any]:
    """Get facilities with applied filters.

    ``viewer`` scopes the candidate pool. Without it a private facility was
    matchable by anyone and its whole record came back in the results (#503) —
    the route resolved a caller for attribution and never used it for this.

    Returns:
        - ``List[ManufacturingFacility]`` for the manufacturing domain.
        - ``List[KitchenCapability]`` for the cooking domain.

    Type boundaries are enforced at load time by the respective OKWService
    methods (``list()`` / ``list_kitchens()``).  Any element that does not
    match the expected type triggers a WARNING log and is dropped from the
    candidate pool before matching begins.
    """
    try:
        # Network-match mode: match against the unified network surface (local ∪
        # MoM) narrowed by the same filters as the browse view. Supersedes the
        # storage/okw_ids pool; the requirement-aware prefilter + candidate cap
        # downstream keep the (potentially large MoM) pool bounded.
        network_filter = getattr(request, "network_filter", None)
        if network_filter:
            allowed = {
                "include_mom",
                "force_refresh",
                "country",
                "city",
                "process",
                "source",
                "status",
                "region",
                "access_type",
            }
            kwargs = {
                k: v
                for k, v in network_filter.items()
                if k in allowed and v is not None
            }
            # Match candidates do not require map coordinates; filter by network
            # space id (local UUID or MoM IRI), not MoM stub UUID5.
            kwargs["require_coords"] = False
            okw_id_subset = [str(i) for i in (request.okw_ids or []) if i is not None]
            if okw_id_subset:
                kwargs["okw_ids"] = okw_id_subset
            if network_filter.get("members_only"):
                auth_service = await AuthenticationService.get_instance()
                kwargs["authors"] = await auth_service.member_account_ids()
            okw_service = await OKWService.get_instance()
            kwargs["viewer"] = viewer
            facilities = await okw_service.get_network_match_facilities(**kwargs)
            logger.info(
                "Network-match candidate pool built",
                extra={
                    "request_id": request_id,
                    "facility_count": len(facilities),
                    "okw_ids": sorted(okw_id_subset) if okw_id_subset else None,
                },
            )
            return facilities

        if domain == "manufacturing":
            expected_type = ManufacturingFacility
            type_label = "ManufacturingFacility"

            inline_okw = getattr(request, "okw_facilities", None)
            if inline_okw is not None:
                facilities = []
                for item in inline_okw:
                    if isinstance(item, ManufacturingFacility):
                        facilities.append(item)
                    elif isinstance(item, dict):
                        try:
                            facilities.append(ManufacturingFacility.from_dict(item))
                        except Exception as e:
                            logger.warning(
                                "Skipping invalid inline OKW facility dict",
                                extra={
                                    "request_id": request_id,
                                    "error": str(e),
                                },
                            )
                    else:
                        logger.warning(
                            "Skipping unexpected inline okw_facilities entry type",
                            extra={
                                "request_id": request_id,
                                "type": type(item).__name__,
                            },
                        )
                logger.info(
                    "Using inline okw_facilities from request body (MATCHING_LOCAL_OKW_JSON_DIR not used)",
                    extra={
                        "request_id": request_id,
                        "domain": domain,
                        "facility_count": len(facilities),
                    },
                )
            else:
                # No inline facilities: resolve the pool from the effective OKW
                # source (env universe; a classic MatchRequest carries no per-request
                # source override). union → storage ∪ MoM, storage → blob only, mom →
                # MoM only; MATCHING_LOCAL_OKW_JSON_DIR handled inside the resolver.
                # One shared resolver keeps this identical to the CLI.
                from src.config.storage_config import resolve_effective_source

                effective_source = resolve_effective_source()
                facilities = await resolve_match_facilities(
                    effective_source=effective_source,
                    viewer=viewer,
                    domain=domain,
                    request_id=request_id,
                )
                logger.info(
                    "Facility candidates resolved via shared resolver",
                    extra={
                        "request_id": request_id,
                        "domain": domain,
                        "effective_source": effective_source,
                        "facility_count": len(facilities),
                    },
                )

        elif domain == "cooking":
            expected_type = KitchenCapability
            type_label = "KitchenCapability"

            inline_okw = getattr(request, "okw_facilities", None)
            if inline_okw is not None:
                facilities = []
                for item in inline_okw:
                    if isinstance(item, KitchenCapability):
                        facilities.append(item)
                    elif isinstance(item, dict):
                        try:
                            facilities.append(KitchenCapability.from_dict(item))
                        except Exception as e:
                            logger.warning(
                                "Skipping invalid inline kitchen capability dict",
                                extra={
                                    "request_id": request_id,
                                    "error": str(e),
                                },
                            )
                    else:
                        logger.warning(
                            "Skipping unexpected inline okw_facilities entry type",
                            extra={
                                "request_id": request_id,
                                "type": type(item).__name__,
                            },
                        )
                logger.info(
                    "Using inline okw_facilities from request body (MATCHING_LOCAL_OKW_JSON_DIR not used)",
                    extra={
                        "request_id": request_id,
                        "domain": domain,
                        "facility_count": len(facilities),
                    },
                )
            else:
                logger.info(
                    "Facility candidates: no inline okw_facilities; checking MATCHING_LOCAL_OKW_JSON_DIR then remote storage",
                    extra={
                        "request_id": request_id,
                        "domain": domain,
                        "cwd": str(Path.cwd()),
                    },
                )
                local_dir = resolve_matching_local_okw_json_dir()
                if local_dir:
                    facilities = load_facilities_from_local_okw_json_dir(
                        local_dir, domain, request_id
                    )
                    logger.info(
                        "Using MATCHING_LOCAL_OKW_JSON_DIR (remote kitchen listing skipped)",
                        extra={
                            "request_id": request_id,
                            "domain": domain,
                            "directory": local_dir,
                            "facility_count": len(facilities),
                        },
                    )
                else:
                    # list_kitchens() scans okw/ recursively, returns KitchenCapability only.
                    okw_service = await OKWService.get_instance()
                    facilities = await okw_service.list_kitchens()
                    logger.info(
                        "Facility candidates loaded from remote kitchen listing "
                        "(MATCHING_LOCAL_OKW_JSON_DIR was unset or invalid)",
                        extra={
                            "request_id": request_id,
                            "domain": domain,
                            "facility_count": len(facilities),
                        },
                    )

        else:
            raise ValueError(f"Unsupported domain: {domain}")

        # ── Type gate ────────────────────────────────────────────────────────
        # The loading methods already enforce types, but we add a runtime
        # assertion here so that any future code path that bypasses the service
        # layer produces a visible, structured warning rather than silent
        # downstream misbehaviour.
        unexpected = [f for f in facilities if not isinstance(f, expected_type)]
        if unexpected:
            logger.warning(
                "Unexpected facility types in capability pool; dropping",
                extra={
                    "domain": domain,
                    "unexpected_count": len(unexpected),
                    "unexpected_types": list({type(f).__name__ for f in unexpected}),
                    "request_id": request_id,
                },
            )
            facilities = [f for f in facilities if isinstance(f, expected_type)]

        total = len(facilities)

        logger.info(
            "Facility load complete",
            extra={
                "domain": domain,
                "facility_count": total,
                "facility_type": type_label,
                "request_id": request_id,
            },
        )

        # Normalize the requested id subset once (ids may be UUIDs or strings).
        okw_id_subset = {str(i) for i in (request.okw_ids or []) if i is not None}

        # Apply filters
        filtered_facilities = []
        for facility in facilities:
            # Convert to dict for filtering logic
            if hasattr(facility, "to_dict"):
                facility_dict = facility.to_dict()
            else:
                facility_dict = facility

            # Apply explicit id-subset filter (facility selection before matching)
            if okw_id_subset and str(facility_dict.get("id")) not in okw_id_subset:
                continue

            # Apply access type filter
            if (
                request.access_type
                and facility_dict.get("access_type") != request.access_type
            ):
                continue

            # Apply facility status filter
            if (
                request.facility_status
                and facility_dict.get("facility_status") != request.facility_status
            ):
                continue

            # Apply location filter
            location_value = facility_dict.get("location", "")
            location_str = str(location_value) if location_value is not None else ""
            if (
                request.location
                and request.location.lower() not in location_str.lower()
            ):
                continue

            filtered_facilities.append(facility)

        # Apply geographic filters from okw_filters (country, region, city)
        _GEO_KEYS = {"country", "region", "city"}
        okw_filters = getattr(request, "okw_filters", None) or {}
        geo_filters = {k: v for k, v in okw_filters.items() if k in _GEO_KEYS}
        if geo_filters:
            filtered_facilities = [
                f for f in filtered_facilities if _matches_filters(f, geo_filters)
            ]

        logger.info(
            f"Filtered facilities: {len(filtered_facilities)} out of {len(facilities)}",
            extra={
                "request_id": request_id,
                "total_facilities": len(facilities),
                "filtered_facilities": len(filtered_facilities),
                "filters_applied": {
                    "access_type": request.access_type,
                    "facility_status": request.facility_status,
                    "location": request.location,
                    "okw_ids": sorted(okw_id_subset) if okw_id_subset else None,
                    **geo_filters,
                },
            },
        )

        return filtered_facilities

    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error getting filtered facilities: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


def _build_cooking_match_explanation(
    supply_tree: Any, facility_id: str, facility_name: str
) -> MatchExplanation:
    """Build a MatchExplanation for a cooking-domain result from the ingredient/tool
    overlap CookingMatcher.generate_supply_tree() already computed (see its
    matched_ingredients/missing_ingredients/matched_tools/missing_tools metadata).

    Without this, cooking results never got a `requirement_matches` explanation
    (that block was gated to `domain == "manufacturing"`), so the frontend's
    coverage badge always fell back to "Coverage unknown" for a real recipe/kitchen
    match.
    """
    metadata = getattr(supply_tree, "metadata", None) or {}
    requirement_matches = (
        [
            RequirementMatchDetail(
                requirement_value=name,
                status=MatchStatus.MATCHED,
                confidence=1.0,
                requirement_source="ingredient",
            )
            for name in metadata.get("matched_ingredients", [])
        ]
        + [
            RequirementMatchDetail(
                requirement_value=name,
                status=MatchStatus.NOT_MATCHED,
                requirement_source="ingredient",
            )
            for name in metadata.get("missing_ingredients", [])
        ]
        + [
            RequirementMatchDetail(
                requirement_value=name,
                status=MatchStatus.MATCHED,
                confidence=1.0,
                requirement_source="equipment",
            )
            for name in metadata.get("matched_tools", [])
        ]
        + [
            RequirementMatchDetail(
                requirement_value=name,
                status=MatchStatus.NOT_MATCHED,
                requirement_source="equipment",
            )
            for name in metadata.get("missing_tools", [])
        ]
    )

    missing_ingredients = metadata.get("missing_ingredients", [])
    missing_tools = metadata.get("missing_tools", [])
    overall_status = (
        MatchStatus.MATCHED
        if not missing_ingredients and not missing_tools
        else MatchStatus.NOT_MATCHED
    )
    confidence = getattr(supply_tree, "confidence_score", 0.0)

    return MatchExplanation(
        facility_id=facility_id,
        facility_name=facility_name,
        overall_status=overall_status,
        overall_confidence=confidence,
        requirement_matches=requirement_matches,
        why_matched=(
            "This kitchen has every ingredient and piece of equipment the recipe calls for."
            if overall_status == MatchStatus.MATCHED
            else ""
        ),
        why_not_matched=(
            ""
            if overall_status == MatchStatus.MATCHED
            else "This kitchen is missing some ingredients or equipment the recipe calls for."
        ),
        matching_layers_used=["direct"],
        missing_capabilities=list(missing_ingredients) + list(missing_tools),
    )


async def _hide_machines(
    solutions: List[dict], facilities: List[Any], viewer: ViewerScope
) -> None:
    """Reduce ``solutions`` to what ``viewer`` may see of each facility's machines."""
    stored = {
        str(facility.id): facility
        for facility in facilities
        if isinstance(facility, ManufacturingFacility)
        and not isinstance(facility, MomSpace)
    }
    matched = [
        (stored[facility_id], part)
        for solution in solutions
        for part in (solution, *solution.get("facility_details", []))
        if (facility_id := str((part.get("facility") or {}).get("id"))) in stored
    ]
    if not matched:
        return
    okw_service = await OKWService.get_instance()
    inventories = await okw_service.visible_inventories(
        [facility for facility, _ in matched], viewer
    )
    for facility, part in matched:
        part["facility"].update(inventories[facility.id])
        if inventories[facility.id]["inventory_hidden"] and part.get("explanation"):
            part["explanation"].hide_machines()


async def _perform_enhanced_matching(
    matching_service: MatchingService,
    requirements_data: Any,
    facilities: List[Any],
    request: MatchRequest,
    request_id: str,
    domain: str = "manufacturing",
    viewer: Optional[ViewerScope] = None,
) -> List[dict]:
    """Perform enhanced matching with LLM support.

    With a ``viewer``, results only show the machines that viewer may see.
    """
    try:
        # Ensure facilities is a list
        if not isinstance(facilities, list):
            if facilities is None:
                facilities = []
            else:
                # If it's a single facility, wrap it in a list
                facilities = [facilities]

        if domain == "manufacturing":
            # Use the existing matching service for manufacturing
            if not isinstance(requirements_data, OKHManifest):
                raise ValueError(
                    "Requirements data must be OKHManifest for manufacturing domain"
                )

            largest_part = _part_size(request.largest_part)
            composite_warning: Optional[str] = None
            solutions = None
            if request.allow_facility_combinations:
                try:
                    solutions = await matching_service.find_composite_matches_with_manifest(
                        okh_manifest=requirements_data,
                        facilities=facilities,
                        max_facilities_per_solution=request.max_facilities_per_solution
                        or 3,
                        return_alternative_solutions=bool(
                            request.return_alternative_solutions
                        ),
                        combination_strategy=request.combination_strategy or "greedy",
                        explicit_domain=domain,
                        largest_part=largest_part,
                    )
                    if not solutions:
                        composite_warning = "Composite solver returned no solutions; falling back to single-facility matching."
                        logger.info(
                            composite_warning,
                            extra={"request_id": request_id, "domain": domain},
                        )
                except Exception as composite_error:
                    composite_warning = (
                        "Composite solver error; falling back to single-facility matching: "
                        f"{type(composite_error).__name__}: {composite_error}"
                    )
                    logger.warning(
                        composite_warning,
                        extra={"request_id": request_id, "domain": domain},
                        exc_info=True,
                    )
            if not solutions:
                solutions = await matching_service.find_matches_with_manifest(
                    okh_manifest=requirements_data,
                    facilities=facilities,
                    explicit_domain=domain,
                    max_solutions=request.max_results,
                    largest_part=largest_part,
                )

            # Convert SupplyTreeSolution objects to dict format expected by API
            results = []
            for solution in solutions:
                representative_tree = None
                if getattr(solution, "all_trees", None):
                    representative_tree = max(
                        solution.all_trees, key=lambda t: t.confidence_score
                    )
                elif hasattr(solution, "tree"):
                    representative_tree = solution.tree

                if not representative_tree:
                    continue

                # Extract facility information from the solution
                facility_name = (
                    representative_tree.facility_name
                    if representative_tree.facility_name
                    else "Unknown Facility"
                )

                # Try to find the facility in the facilities list to get its ID
                facility_id = None
                facility_data = None
                representative_okw_ref = (
                    str(representative_tree.okw_reference)
                    if getattr(representative_tree, "okw_reference", None)
                    else None
                )
                for facility in facilities:
                    if (
                        representative_okw_ref
                        and str(getattr(facility, "id", "")) == representative_okw_ref
                    ):
                        facility_id = representative_okw_ref
                        facility_data = (
                            facility.to_dict()
                            if hasattr(facility, "to_dict")
                            else facility
                        )
                        break
                    if hasattr(facility, "name") and facility.name == facility_name:
                        facility_id = str(facility.id)
                        facility_data = facility.to_dict()
                        break
                    elif (
                        isinstance(facility, dict)
                        and facility.get("name") == facility_name
                    ):
                        facility_id = facility.get("id", "unknown")
                        facility_data = facility
                        break

                # If we couldn't find the facility, try to extract from tree metadata
                if not facility_id:
                    facility_id = (
                        representative_tree.metadata.get("facility_id")
                        if representative_tree.metadata
                        else None
                    )
                    if not facility_id:
                        # Generate a fallback ID when facility_id is not available
                        # This is a temporary identifier for the response, not a stored facility ID
                        from uuid import uuid4

                        facility_id = str(uuid4())[:8]

                # Create solution dict in expected format
                if not facility_data:
                    facility_data = {
                        "id": facility_id,
                        "name": facility_name,
                    }
                elif isinstance(facility_data, dict):
                    facility_data.setdefault("id", facility_id)
                    facility_data.setdefault("name", facility_name)

                solution_dict = {
                    "tree": representative_tree.to_dict(),
                    "facility": facility_data,
                    "facility_id": facility_id,
                    "facility_name": facility_name,
                    "match_type": "manufacturing",
                    "confidence": (
                        representative_tree.confidence_score
                        if representative_tree.confidence_score
                        else solution.score
                    ),
                    "score": solution.score,
                    "machine_fit": solution.machine_fit,
                    "metrics": solution.metrics,
                }
                if len(getattr(solution, "all_trees", [])) > 1:
                    solution_dict["facility_ids"] = [
                        str(tree.okw_reference)
                        for tree in solution.all_trees
                        if getattr(tree, "okw_reference", None)
                    ]
                    solution_dict["facility_names"] = [
                        tree.facility_name for tree in solution.all_trees
                    ]
                    solution_dict["is_composite"] = True
                    solution_dict["solution"] = solution.to_dict()
                    facility_details = []
                    for tree in solution.all_trees:
                        tree_facility_data = None
                        tree_facility_id = (
                            str(tree.okw_reference) if tree.okw_reference else None
                        )
                        for facility in facilities:
                            if (
                                tree_facility_id
                                and str(getattr(facility, "id", "")) == tree_facility_id
                            ):
                                tree_facility_data = (
                                    facility.to_dict()
                                    if hasattr(facility, "to_dict")
                                    else facility
                                )
                                break
                            if (
                                hasattr(facility, "name")
                                and facility.name == tree.facility_name
                            ):
                                tree_facility_data = (
                                    facility.to_dict()
                                    if hasattr(facility, "to_dict")
                                    else facility
                                )
                                if not tree_facility_id:
                                    tree_facility_id = str(getattr(facility, "id", ""))
                                break
                        if not tree_facility_data:
                            tree_facility_data = {
                                "id": tree_facility_id,
                                "name": tree.facility_name,
                            }
                        facility_details.append(
                            {
                                "facility_id": tree_facility_id,
                                "facility_name": tree.facility_name,
                                "facility": tree_facility_data or {},
                            }
                        )
                    solution_dict["facility_details"] = facility_details
                if composite_warning:
                    solution_dict["warning"] = composite_warning
                results.append(solution_dict)

            # Add match explanations if requested
            if (
                getattr(request, "include_explanation", False)
                and results
                and domain == "manufacturing"
            ):
                by_id = {str(facility.id): facility for facility in facilities}
                for result in results:
                    try:
                        result["explanation"] = (
                            await matching_service.get_match_explanation(
                                requirements_data,
                                by_id[str(result["facility_id"])],
                                domain,
                                largest_part,
                            )
                        )
                    except Exception as e:
                        logger.warning(
                            f"Failed to generate explanation for {result.get('facility_name')}: {e}",
                            extra={"request_id": request_id},
                        )
                        result["explanation"] = None
                        result["explanation_human"] = "No explanation is available."

            # After the explanations, which need the whole facility.
            if viewer is not None:
                await _hide_machines(results, facilities, viewer)
            for result in results:
                explanation = result.get("explanation")
                if explanation:
                    result["explanation"] = explanation.to_dict()
                    result["explanation_human"] = explanation.to_human_readable()
        elif domain == "cooking":
            # Use cooking domain extractor and matcher
            from ...domains.cooking.extractors import CookingExtractor
            from ...domains.cooking.matchers import CookingMatcher

            extractor = CookingExtractor()
            matcher = CookingMatcher()

            # Extract requirements from recipe
            extraction_result = extractor.extract_requirements(requirements_data)
            requirements = extraction_result.data if extraction_result.data else None

            if not requirements:
                raise ValueError("Failed to extract requirements from recipe")

            # Match against each kitchen
            results = []
            for kitchen in facilities:
                # Convert kitchen to dict if it's a ManufacturingFacility object
                if hasattr(kitchen, "to_dict"):
                    kitchen_dict = kitchen.to_dict()
                else:
                    kitchen_dict = kitchen

                # Extract capabilities from kitchen
                capabilities_result = extractor.extract_capabilities(kitchen_dict)
                capabilities = (
                    capabilities_result.data if capabilities_result.data else None
                )

                if not capabilities:
                    continue

                # Generate supply tree with kitchen and recipe names
                kitchen_name = (
                    kitchen_dict.get("name", "Unknown Kitchen")
                    if isinstance(kitchen_dict, dict)
                    else getattr(kitchen, "name", "Unknown Kitchen")
                )
                recipe_name = (
                    requirements_data.get("name", "Unknown Recipe")
                    if isinstance(requirements_data, dict)
                    else getattr(requirements_data, "name", "Unknown Recipe")
                )
                supply_tree = matcher.generate_supply_tree(
                    requirements, capabilities, kitchen_name, recipe_name
                )

                # Create a simple solution dict with unique ID
                kitchen_id = (
                    kitchen_dict.get("id", kitchen_dict.get("storage_key", "unknown"))
                    if isinstance(kitchen_dict, dict)
                    else (str(kitchen.id) if hasattr(kitchen, "id") else "unknown")
                )
                kitchen_name_for_solution = (
                    kitchen_dict.get("name", "Unknown Kitchen")
                    if isinstance(kitchen_dict, dict)
                    else getattr(kitchen, "name", "Unknown Kitchen")
                )
                solution = {
                    "tree": (
                        supply_tree.to_dict()
                        if hasattr(supply_tree, "to_dict")
                        else supply_tree
                    ),
                    "facility": kitchen_dict,
                    "facility_id": kitchen_id,
                    "facility_name": kitchen_name_for_solution,
                    "match_type": "cooking",
                    "confidence": (
                        supply_tree.confidence_score
                        if hasattr(supply_tree, "confidence_score")
                        else 0.8
                    ),
                }
                if getattr(request, "include_explanation", False):
                    explanation = _build_cooking_match_explanation(
                        supply_tree, str(kitchen_id), kitchen_name_for_solution
                    )
                    solution["explanation"] = explanation.to_dict()
                    solution["explanation_human"] = explanation.to_human_readable()
                results.append(solution)
        else:
            raise ValueError(f"Unsupported domain: {domain}")

        # Results are already in dict format (manufacturing) or list of dicts (cooking)
        # No need for additional conversion
        matching_results = results

        logger.info(
            f"Enhanced matching completed: {len(matching_results)} results",
            extra={
                "request_id": request_id,
                "results_count": len(matching_results),
                "llm_used": request.use_llm,
                "min_confidence": request.min_confidence,
            },
        )

        return matching_results

    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error in enhanced matching: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


async def _process_matching_results(
    results: List[dict],
    request: MatchRequest,
    request_id: str,
    domain: str = "manufacturing",
) -> List[dict]:
    """Process and format matching results."""
    try:
        # Filter by confidence threshold (use score if confidence not available)
        filtered_results = [
            result
            for result in results
            if result.get("confidence", result.get("score", 0))
            >= request.min_confidence
        ]

        # Sort by confidence/score (highest first), unverified sizes last among equals
        filtered_results.sort(
            key=lambda x: (
                x.get("confidence", x.get("score", 0)),
                x.get("machine_fit") != "unverified",
            ),
            reverse=True,
        )

        # Limit results
        if request.max_results:
            filtered_results = filtered_results[: request.max_results]

        # Add enhanced metadata
        for i, result in enumerate(filtered_results):
            result["rank"] = i + 1
            result["match_type"] = result.get("match_type", "unknown")
            result["processing_timestamp"] = datetime.now().isoformat()

        logger.info(
            f"Processed matching results: {len(filtered_results)} solutions",
            extra={
                "request_id": request_id,
                "original_count": len(results),
                "filtered_count": len(filtered_results),
                "min_confidence": request.min_confidence,
                "max_results": request.max_results,
            },
        )

        return filtered_results

    except Exception as e:
        # Use standardized error handler
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error processing matching results: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_response.model_dump(mode="json"),
        )


async def _validate_results(
    results: List[dict], request_id: str
) -> List[ValidationResult]:
    """Validate matching results."""
    try:
        validation_results = []

        for result in results:
            # Basic validation
            is_valid = True
            errors = []
            warnings = []
            suggestions = []

            # Check required fields
            if not result.get("facility_id"):
                is_valid = False
                errors.append("Missing facility_id")

            if not result.get("confidence"):
                warnings.append("Missing confidence score")

            # Check confidence range
            confidence = result.get("confidence", 0)
            if confidence < 0 or confidence > 1:
                is_valid = False
                errors.append(f"Invalid confidence score: {confidence}")

            # Generate suggestions
            if confidence < 0.5:
                suggestions.append("Consider reviewing the matching criteria")

            validation_result = ValidationResult(
                is_valid=is_valid,
                score=confidence,
                errors=errors,
                warnings=warnings,
                suggestions=suggestions,
            )

            validation_results.append(validation_result)

        return validation_results

    except Exception as e:
        logger.error(
            f"Error validating results: {str(e)}",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        return []


def _matches_filters(facility, filters: dict) -> bool:
    """Check if a facility matches the provided filters"""
    try:
        # Ensure filters is a dict
        if not isinstance(filters, dict):
            logger.warning(
                f"Filters must be a dict, got {type(filters)}. Returning True to include facility."
            )
            return True

        # Convert facility to dict if it's a ManufacturingFacility object
        if hasattr(facility, "to_dict"):
            facility_dict = facility.to_dict()
        else:
            facility_dict = facility

        facility_location = facility_dict.get("location", {})

        # Location filter (nested format: {"location": {"country": ..., "city": ...}})
        if "location" in filters and isinstance(facility_location, dict):
            location_filter = filters["location"]
            if "country" in location_filter:
                if (
                    facility_location.get("country", "").lower()
                    != location_filter["country"].lower()
                ):
                    return False
            if "city" in location_filter:
                if (
                    facility_location.get("city", "").lower()
                    != location_filter["city"].lower()
                ):
                    return False

        # Geographic filters (flat keys: country, region, city — string or list)
        if isinstance(facility_location, dict):
            for geo_key in ("country", "region", "city"):
                if geo_key in filters:
                    filter_val = filters[geo_key]
                    allowed = (
                        [filter_val]
                        if isinstance(filter_val, str)
                        else list(filter_val)
                    )
                    facility_val = (facility_location.get(geo_key) or "").lower()
                    if not any(v.lower() == facility_val for v in allowed if v):
                        return False

        # Capability filter
        if "capabilities" in filters:
            required_capabilities = filters["capabilities"]
            equipment = facility_dict.get("equipment", [])
            facility_capabilities = []
            for cap in equipment:
                if isinstance(cap, dict):
                    facility_capabilities.append(
                        cap.get("equipment_type", cap.get("name", "")).lower()
                    )
                elif hasattr(cap, "equipment_type"):
                    facility_capabilities.append(str(cap.equipment_type).lower())
            for required_cap in required_capabilities:
                if required_cap.lower() not in facility_capabilities:
                    return False

        # Access type filter
        if "access_type" in filters:
            access_type = facility_dict.get("access_type", "")
            if isinstance(access_type, str):
                if access_type.lower() != filters["access_type"].lower():
                    return False
            elif hasattr(access_type, "value"):
                if access_type.value.lower() != filters["access_type"].lower():
                    return False

        # Facility status filter
        if "facility_status" in filters:
            facility_status = facility_dict.get("facility_status", "")
            if isinstance(facility_status, str):
                if facility_status.lower() != filters["facility_status"].lower():
                    return False
            elif hasattr(facility_status, "value"):
                if facility_status.value.lower() != filters["facility_status"].lower():
                    return False

        return True
    except Exception as e:
        facility_name = (
            getattr(facility, "name", "Unknown")
            if hasattr(facility, "name")
            else str(facility)
        )
        logger.warning(
            f"Error applying filters to facility {facility_name}: {e}", exc_info=True
        )
        return True  # Default to including the facility if filter fails


@router.post(
    "/simulate",
    response_model=SimulateResponse,
    summary="Simulate Supply Tree Execution",
    description="""
    Simulate the execution of a supply tree.
    
    This endpoint simulates the execution of a supply tree by analyzing
    resource availability, critical paths, and potential bottlenecks.
    """,
)
@api_endpoint(success_message="Simulation completed successfully", include_metrics=True)
@track_performance("match_simulate")
async def simulate_supply_tree(
    request: SimulateRequest, http_request: Request = None
) -> SimulateResponse:
    """Simulate execution of a supply tree."""
    request_id = (
        getattr(http_request.state, "request_id", None) if http_request else None
    )
    start_time = datetime.now()

    try:
        # Extract supply tree and parameters
        supply_tree = request.supply_tree
        parameters = request.parameters

        # Parse start time
        try:
            start_time_parsed = datetime.fromisoformat(
                parameters.start_time.replace("Z", "+00:00")
            )
        except ValueError:
            error_response = create_error_response(
                error=f"Invalid start_time format: {parameters.start_time}",
                status_code=status.HTTP_400_BAD_REQUEST,
                request_id=request_id,
                suggestion="Please provide start_time in ISO format (e.g., '2023-01-01T00:00:00Z')",
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_response.model_dump(mode="json"),
            )

        # Extract estimated time from supply tree
        estimated_time_str = supply_tree.get("estimated_time", "2 weeks")

        # Simple time estimation (in a full implementation, this would be more sophisticated)
        # For now, we'll add a fixed duration to the start time
        days_to_add = 7  # Default to 1 week
        if "week" in estimated_time_str.lower():
            try:
                weeks = int(estimated_time_str.split()[0])
                days_to_add = weeks * 7
            except (ValueError, IndexError):
                pass
        elif "day" in estimated_time_str.lower():
            try:
                days_to_add = int(estimated_time_str.split()[0])
            except (ValueError, IndexError):
                pass

        from datetime import timedelta

        completion_time = start_time_parsed + timedelta(days=days_to_add)

        # Calculate critical path (simplified - in full implementation would analyze workflow DAG)
        critical_path = []
        if supply_tree.get("capabilities_used"):
            for i, capability in enumerate(
                supply_tree["capabilities_used"][:3]
            ):  # Limit to first 3
                critical_path.append(
                    {
                        "step": capability,
                        "duration": (
                            f"{days_to_add // len(supply_tree['capabilities_used'])} days"
                            if supply_tree["capabilities_used"]
                            else "1 day"
                        ),
                    }
                )

        # Identify bottlenecks (simplified)
        bottlenecks = []
        resource_utilization = {"equipment": {}, "labor": {}}

        # If resource availability is provided, calculate utilization
        if parameters.resource_availability:
            for resource, availability in parameters.resource_availability.items():
                # Simplified utilization calculation
                utilization = 0.75  # Default
                if isinstance(availability, dict) and "capacity" in availability:
                    capacity = availability.get("capacity", 1)
                    if capacity > 0:
                        utilization = min(1.0, 0.75 / capacity)

                if utilization > 0.9:
                    bottlenecks.append(
                        {
                            "resource": resource,
                            "utilization": round(utilization, 2),
                            "impact": "high",
                        }
                    )

                # Categorize as equipment or labor
                if "machine" in resource.lower() or "equipment" in resource.lower():
                    resource_utilization["equipment"][resource] = round(utilization, 2)
                else:
                    resource_utilization["labor"][resource] = round(utilization, 2)

        logger.info(
            f"Simulation completed successfully",
            extra={
                "request_id": request_id,
                "supply_tree_id": supply_tree.get("id"),
                "completion_time": completion_time.isoformat(),
                "bottlenecks_count": len(bottlenecks),
            },
        )

        return SimulateResponse(
            status="success",
            message="Simulation completed successfully",
            timestamp=datetime.now(),
            request_id=request_id,
            completion_time=completion_time.isoformat(),
            critical_path=critical_path,
            bottlenecks=bottlenecks,
            resource_utilization=resource_utilization,
        )

    except HTTPException:
        raise
    except Exception as e:
        error_response = create_error_response(
            error=e,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
            suggestion="Please try again or contact support if the issue persists",
        )
        logger.error(
            f"Error simulating supply tree: {str(e)}",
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


@router.post(
    "/export/contacts",
    summary="Export matched facilities as a contact list",
    description=(
        "Turn selected match results into a contact list — CSV by default, JSON "
        "for tooling. Coordination happens outside OHM, so this is the way a "
        "result leaves it.\n\n"
        "Stateless: the selected solutions are sent in the request and nothing "
        "is stored. The facility objects travel with them rather than being "
        "looked up, because a match may include Maps-of-Making rows whose ids "
        "cannot be resolved locally.\n\n"
        "The result is a **snapshot** of the match that produced it. The design "
        "and timestamp ride in the file header and the filename, so two exports "
        "taken days apart can be diffed to see which facilities dropped out."
    ),
    responses={200: {"content": {"text/csv": {}, "application/json": {}}}},
)
async def export_match_contacts(request: ContactExportRequest) -> Response:
    rows = contact_rows([s.model_dump() for s in request.solutions])
    if request.format == "json":
        body = to_json(rows, request.design_name, request.matched_at)
        media_type = "application/json"
    else:
        body = to_csv(rows, request.design_name, request.matched_at)
        media_type = "text/csv"
    filename = export_filename(request.design_name, request.format, request.matched_at)
    return Response(
        content=body.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

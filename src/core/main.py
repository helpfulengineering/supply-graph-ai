import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config import settings

# Import new standardized API components
from src.core.api.error_handlers import (
    general_exception_handler,
    http_exception_handler,
    validation_exception_handler,
)
from src.core.api.account_attempts import (
    finish_saving,
    invalid_request_handler,
    refusal_handler,
)
from src.core.api.middleware import setup_api_middleware
from src.core.auth.refusals import Refusal
from src.core.api.routes.convert import router as convert_router
from src.core.api.routes.federation import router as federation_router
from src.core.api.routes.identity import router as identity_router
from src.core.api.routes.storage import router as storage_router
from src.core.api.routes.llm import router as llm_router
from src.core.api.routes.match import router as match_router
from src.core.api.routes.asset import router as asset_router
from src.core.api.routes.okh import router as okh_router
from src.core.api.routes.okw import router as okw_router
from src.core.api.routes.okw_machines import router as okw_machines_router
from src.core.api.routes.package import router as package_router
from src.core.api.routes.rfq import router as rfq_router
from src.core.api.routes.rules import router as rules_router
from src.core.api.routes.supply_tree import router as supply_tree_router
from src.core.api.routes.taxonomy import router as taxonomy_router
from src.core.api.routes.file_types import router as file_types_router
from src.core.api.routes.utility import router as utility_router
from src.core.domains.cooking.extractors import CookingExtractor
from src.core.domains.cooking.matchers import CookingMatcher
from src.core.domains.cooking.validation.compatibility import CookingValidatorCompat
from src.core.domains.manufacturing.okh_extractor import OKHExtractor
from src.core.domains.manufacturing.okh_matcher import OKHMatcher

from src.core.domains.manufacturing.validation.okh_validator import (
    ManufacturingOKHValidator,
)
from src.core.errors.metrics import get_metrics_tracker
from src.core.registry.domain_registry import (
    DomainMetadata,
    DomainRegistry,
    DomainStatus,
)
from src.core.services.auth_service import AuthenticationService
from src.core.services.matching_service import MatchingService
from src.core.services.storage_service import StorageService
from src.core.utils.logging import get_logger, setup_logging

from .version import get_version

# Setup logging - convert string LOG_LEVEL to integer
_log_level_str = (
    settings.LOG_LEVEL.upper() if isinstance(settings.LOG_LEVEL, str) else "INFO"
)
_log_level_int = getattr(logging, _log_level_str, logging.INFO)
setup_logging(level=_log_level_int, log_file=settings.LOG_FILE)

# Get logger for this module
logger = get_logger(__name__)


# Define lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for FastAPI application with graceful shutdown.

    Uvicorn handles SIGTERM/SIGINT signals and will call the shutdown phase
    of this lifespan context manager. We don't need to handle signals directly.
    """
    try:
        logger.info("Starting application")

        # Startup posture: validate config before anything else. Hard-fails in
        # production on invalid/missing config; warns and degrades otherwise.
        from src.config.schema import enforce_startup_config

        enforce_startup_config()

        # Initialize storage
        logger.info("Initializing storage service")
        storage_service = await StorageService.get_instance()

        # A configuration written by the storage-config API wins over the
        # environment (#377). It is read here, before the storage service is
        # configured, because it cannot live in the object store it configures:
        # credentials for a new provider written into the old one would be
        # orphaned by the switch. `load_config` never raises — a corrupt file
        # falls back to the environment rather than stopping the process.
        from .services.storage_config_store import load_config as _load_storage_config

        persisted_storage_config = _load_storage_config()
        active_storage_config = persisted_storage_config or settings.STORAGE_CONFIG
        if persisted_storage_config is not None:
            logger.info(
                "Using persisted storage configuration (provider=%s)",
                persisted_storage_config.provider,
            )

        try:
            await storage_service.configure(active_storage_config)
        except Exception as e:
            # Storage connection failure shouldn't prevent app startup
            # Log error but continue - storage operations will fail gracefully
            logger.warning(
                f"Storage service initialization failed: {e}. "
                f"Application will start but storage operations may be unavailable. "
                f"This may be a temporary network issue."
            )

        # Start the liveness marker (#544) so the CLI, which cannot
        # authenticate to this API, and this API itself on its next boot, can
        # tell it is running and what it is serving without an HTTP call. Only
        # once storage actually connected — a marker for a backend the API
        # never reached would be worse than no marker.
        #
        # Never fatal: this is a local-disk write to whatever directory holds
        # the saved storage configuration, and that directory may not be
        # writable — a bare `docker run` with no OHM_STORAGE_CONFIG_PATH falls
        # back to a home directory this image does not create (the same class
        # of failure OHM_FEDERATION_DATA_DIR's default already hit; see the
        # Dockerfile). A node that refuses to start because it cannot write a
        # heartbeat file would be a worse failure than the one this fixes;
        # `ohm storage status` simply reports `absent` until this succeeds.
        if getattr(storage_service, "_configured", False) and storage_service.manager:
            try:
                from .services import storage_liveness

                storage_liveness.start(
                    storage_service.manager.config.provider,
                    storage_service.manager.config.bucket_name,
                )
            except Exception as e:  # noqa: BLE001 — see comment above
                logger.warning(
                    "Could not start the storage liveness marker: %s. "
                    "`ohm storage status` will report no marker until this "
                    "succeeds; storage itself is unaffected.",
                    e,
                )

        # Ensure directory structure exists (lazy initialization)
        # This allows the application to self-bootstrap on first run
        try:
            from .storage.organizer import StorageOrganizer

            organizer = StorageOrganizer(storage_service.manager)
            # Check if structure exists by looking for a known placeholder.
            # This must name a key the organizer actually writes: it seeds the
            # domain roots and enforces nothing beneath them, so a probe for a
            # subdirectory never finds anything and re-seeds on every startup.
            try:
                await storage_service.manager.get_object("okh/.gitkeep")
                logger.debug("Storage directory structure already exists")
            except FileNotFoundError:
                logger.info("Storage directory structure not found, creating it...")
                result = await organizer.create_directory_structure()
                logger.info(f"Created {result['total_created']} directories in storage")
        except Exception as e:
            # Log but don't fail startup - directory structure is not critical
            logger.warning(
                f"Failed to ensure directory structure exists: {e}. Continuing startup...",
                exc_info=True,  # Include full traceback for debugging
            )

        # Initialize authentication service
        logger.info("Initializing authentication service")
        await AuthenticationService.get_instance()

        # Move what an older version kept on this server's disk: the sign-up
        # setting and members' identity keys. Say so when any are missing or
        # unreadable. None of it is a reason to refuse to start.
        try:
            from .auth.registration import adopt_legacy_file

            await adopt_legacy_file(storage_service.manager)
        except Exception as e:  # noqa: BLE001 (the file still counts until moved)
            logger.error("Could not move the sign-up setting into storage: %s", e)
        try:
            auth = await AuthenticationService.get_instance()
            await auth.adopt_disk_identities()
            await auth.warn_of_lost_identities()
        except Exception as e:  # noqa: BLE001 (the files on disk are left alone)
            logger.error("Could not check members' identity keys: %s", e)
        try:
            auth = await AuthenticationService.get_instance()
            await auth.warn_of_admin_grants()
        except Exception as e:  # noqa: BLE001 (they give nothing, listed or not)
            logger.error("Could not check for admin grants: %s", e)

        # Activate any LLM credential that was saved through the API.
        #
        # Saving a credential and activating it had different lifetimes: the
        # key persisted to storage, but the activation only ever touched the
        # in-process LLM service — so a key saved through Settings was live in
        # the one worker that handled the request, and /api/llm/health, which
        # reports in-process state, said "unavailable" everywhere else. This
        # runs after storage is configured, because that is where the
        # credentials live.
        #
        # Never fatal: an LLM is optional, and generation degrades to heuristic
        # extraction without one. A node that refuses to start because a stored
        # key expired would be a worse failure than the one this fixes.
        try:
            from .llm.credentials import activate_stored_credentials
            from .llm.service import LLMService
            from .storage.llm_credential_store import LLMCredentialStore
            from src.config.llm_config import CredentialManager

            await activate_stored_credentials(
                await LLMService.get_instance(),
                LLMCredentialStore(storage_service, CredentialManager()),
            )
        except Exception as e:  # noqa: BLE001 — LLM is optional
            logger.warning(
                "Could not activate stored LLM credentials: %s. "
                "Generation will fall back to heuristic extraction.",
                e,
            )

        # Register domain components
        logger.info("Registering domain components")
        await register_domain_components()

        if settings.OHM_FEDERATION_ENABLED:
            from .federation.service import FederationService

            logger.info(
                "Federation enabled (OHM_FEDERATION_ENABLED=true); "
                f"data_dir={settings.OHM_FEDERATION_DATA_DIR}"
            )
            try:
                from src.config.settings import API_PORT

                fed = await FederationService.get_instance()
                if fed.identity:
                    logger.info(f"Federation node DID: {fed.identity.did}")
                fed.start_mdns(API_PORT)
                fed.start_sync_loop()
            except Exception as e:
                logger.error(
                    "Federation failed to initialize (API will continue; "
                    "/v1/api/federation/* may return errors): %s",
                    e,
                    exc_info=True,
                )
        else:
            logger.info(
                "Federation disabled (set OHM_FEDERATION_ENABLED=true in the "
                "server process environment to enable /v1/api/federation/*)"
            )

        if settings.MATCHING_EAGER_INIT:
            logger.info(
                "Pre-initializing matching service (MATCHING_EAGER_INIT=true, "
                "timeout=%ss)",
                settings.MATCHING_INIT_TIMEOUT_SECONDS,
            )
            try:
                await asyncio.wait_for(
                    MatchingService.get_instance(),
                    timeout=settings.MATCHING_INIT_TIMEOUT_SECONDS,
                )
                logger.info("Matching service pre-initialization complete")
            except asyncio.TimeoutError:
                logger.error(
                    "Matching service pre-init timed out after %ss; "
                    "/health/readiness will report not_ready until init completes",
                    settings.MATCHING_INIT_TIMEOUT_SECONDS,
                )
            except Exception as e:
                logger.error(
                    "Matching service pre-init failed: %s. "
                    "Readiness will stay not_ready until init succeeds.",
                    e,
                    exc_info=True,
                )
        else:
            logger.info(
                "Skipping matching service pre-init (MATCHING_EAGER_INIT=false); "
                "first POST /match may stall while NLP loads"
            )

        logger.info("Application startup complete")

        yield

    except Exception as e:
        logger.error("Error during startup", exc_info=True)
        raise
    finally:
        logger.info("Shutting down application")
        # Cleanup resources
        # Uvicorn will wait for in-flight requests to complete before calling this
        await finish_saving()
        await cleanup_resources()
        logger.info("Application shutdown complete")


# Create FastAPI app with lifespan
app = FastAPI(
    title="Open Hardware Manager API",
    description="API for matching OKH requirements with OKW capabilities",
    version=get_version(),
    lifespan=lifespan,
)

# Set up standardized error handlers
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(Exception, general_exception_handler)

# Set up API middleware
metrics_tracker = get_metrics_tracker()
setup_api_middleware(app, metrics_tracker)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Root endpoint
@app.get("/", tags=["system"])
async def root():
    """Root endpoint with API information."""
    return {
        "message": "Open Hardware Manager API",
        "version": get_version(),
        "docs": {"main": "/docs", "v1": "/v1/docs"},
        "health": "/health",
        "api": "/v1",
    }


# Health check endpoint
@app.get("/health", tags=["system"])
async def health_check():
    """Health check endpoint with a storage-config fingerprint.

    Always returns 200 when the process is up (suitable as a liveness probe).
    ``status`` is ``degraded`` when a saved storage configuration exists but
    cannot be used, with the reason in ``storage.config_error``.
    Also reports the resolved storage target (provider / account / container) and
    object counts under ``okh/``/``okw/`` so config/data drift is visible from a
    public endpoint and can be asserted by the deploy gate. The fingerprint is
    best-effort and time-boxed — storage being down or slow never fails /health.
    """
    result = {
        "status": "ok",
        "domains": list(DomainRegistry.get_registered_domains()),
        "version": get_version(),
        # The commit this image was built from, baked in at build time.
        # `version` cannot identify a build: republishing a release tag produces
        # a new image reporting the SAME version, so a deploy that fails to roll
        # over passes a version check while serving the old code. This is what
        # the deploy gate asserts against.
        "build": os.getenv("GIT_SHA", "unknown"),
    }
    try:
        storage_service = await StorageService.get_instance()
        result["storage"] = await asyncio.wait_for(
            storage_service.get_config_fingerprint(), timeout=5.0
        )
    except Exception as e:
        result["storage"] = {"error": str(e)}

    # Whether this process's live backend still agrees with the saved
    # configuration (#545). Best-effort and separate from the fingerprint
    # try/except above: a marker read failing must not hide the fingerprint
    # that did succeed, or vice versa.
    try:
        from .services.storage_reconfigure import restart_pending_info

        result["storage"]["restart_required"] = restart_pending_info().pending
    except Exception:
        pass

    # A saved configuration that can't be used (#665): boot fell back to the
    # environment, whose default is local disk, so "ok" here would describe an
    # empty node over data that is somewhere else. Still 200 — this is the
    # liveness probe — but the body says so.
    try:
        from .services.storage_config_store import saved_config_problem

        problem = saved_config_problem()
        if problem:
            result["status"] = "degraded"
            result["storage"]["config_error"] = problem
    except Exception:
        pass
    return result


# Liveness probe endpoint
@app.get("/health/liveness", tags=["system"])
async def liveness_check():
    """Liveness probe endpoint for container orchestration.

    This endpoint indicates that the application process is alive.
    It should return quickly and not check external dependencies.
    Used by Kubernetes, Cloud Run, ECS, etc. to determine if the container should be restarted.
    """
    return {"status": "alive", "version": get_version()}


# Readiness probe endpoint
@app.get("/health/readiness", tags=["system"])
async def readiness_check():
    """Readiness probe endpoint for container orchestration.

    This endpoint checks if the application is ready to serve traffic.
    It verifies that critical dependencies (storage, auth service, domains) are initialized.
    Used by Kubernetes, Cloud Run, ECS, etc. to determine if traffic should be routed to this instance.
    """
    checks = {
        "storage": False,
        "auth_service": False,
        "domains": False,
        "matching_service": MatchingService.is_ready(),
    }
    errors = []

    # Check storage service
    try:
        storage_service = await StorageService.get_instance()
        if storage_service:
            checks["storage"] = True
    except Exception as e:
        errors.append(f"Storage service not ready: {str(e)}")

    # Check authentication service
    try:
        auth_service = await AuthenticationService.get_instance()
        if auth_service:
            checks["auth_service"] = True
    except Exception as e:
        errors.append(f"Authentication service not ready: {str(e)}")

    # Check domain registration
    try:
        domains = list(DomainRegistry.get_registered_domains())
        if domains:
            checks["domains"] = True
    except Exception as e:
        errors.append(f"Domain registration failed: {str(e)}")

    if settings.MATCHING_EAGER_INIT and not checks["matching_service"]:
        errors.append("Matching service not ready")

    # Determine overall readiness
    all_ready = all(checks.values())
    readiness_status = "ready" if all_ready else "not_ready"

    response = {
        "status": readiness_status,
        "checks": checks,
        "version": get_version(),
        "domains": (
            list(DomainRegistry.get_registered_domains()) if checks["domains"] else []
        ),
    }

    if errors:
        response["errors"] = errors

    # Return appropriate status code
    status_code = (
        status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    )

    return Response(
        content=json.dumps(response),
        status_code=status_code,
        media_type="application/json",
    )


# Create a versioned API
api_v1 = FastAPI(
    title="Open Hardware Manager API v1",
    description="Version 1 of the Open Hardware Manager API",
    version=get_version(),
)

# A mounted sub-app has its own outermost error middleware, so the handlers
# registered on `app` above never see an exception raised under /v1: the client
# got a bare text/plain "Internal Server Error" and the parent's handler logged
# a response it could no longer send. The catch-all is registered here too.
# HTTPException and validation errors deliberately keep FastAPI's {"detail": ...}
# body under /v1 — the CLI reads that key, and the envelope has no `detail`. The
# two handlers below keep it too, and add a `reason` beside it.
api_v1.add_exception_handler(Exception, general_exception_handler)
api_v1.add_exception_handler(Refusal, refusal_handler)
api_v1.add_exception_handler(RequestValidationError, invalid_request_handler)

# Include routers - those with prefixes don't need additional prefixes
api_v1.include_router(match_router, prefix="/api/match", tags=["match"])
api_v1.include_router(okh_router, prefix="/api/okh", tags=["okh"])
api_v1.include_router(okw_router, prefix="/api/okw", tags=["okw"])
api_v1.include_router(okw_machines_router, prefix="/api/okw", tags=["okw"])
api_v1.include_router(asset_router, prefix="/api/asset", tags=["asset"])
api_v1.include_router(
    supply_tree_router, tags=["supply-tree"]
)  # Already has /api/supply-tree prefix
api_v1.include_router(
    utility_router, tags=["utility"]
)  # Already has /api/utility prefix
api_v1.include_router(
    package_router, tags=["package"]
)  # Already has /api/package prefix
api_v1.include_router(llm_router, tags=["llm"])  # Already has /api/llm prefix
api_v1.include_router(
    rules_router, tags=["rules"]
)  # Already has /api/match/rules prefix
api_v1.include_router(
    convert_router, tags=["convert"]
)  # Already has /api/convert prefix
api_v1.include_router(
    taxonomy_router, tags=["taxonomy"]
)  # Already has /api/taxonomy prefix
api_v1.include_router(
    file_types_router, tags=["file-types"]
)  # Already has /api/file-types prefix
api_v1.include_router(rfq_router, tags=["rfq"])  # Already has /api/rfq prefix
api_v1.include_router(
    federation_router, tags=["federation"]
)  # Already has /api/federation prefix
api_v1.include_router(identity_router, prefix="/api/identity", tags=["identity"])
api_v1.include_router(storage_router, prefix="/api/storage", tags=["storage"])

# Mount the versioned API
app.mount("/v1", api_v1)


# Register domain components function (now called from lifespan)
async def register_domain_components():
    """Register all domain components with the unified registry."""

    # Register Cooking domain
    cooking_metadata = DomainMetadata(
        name="cooking",
        display_name="Cooking & Food Preparation",
        description="Domain for recipe and kitchen capability matching",
        version=get_version(),
        status=DomainStatus.ACTIVE,
        supported_input_types={"recipe", "kitchen"},
        supported_output_types={"cooking_workflow", "meal_plan"},
        documentation_url="https://docs.ohm.org/domains/cooking",
        maintainer="OHM Cooking Team",
    )

    DomainRegistry.register_domain(
        domain_name="cooking",
        extractor=CookingExtractor(),
        matcher=CookingMatcher(),
        validator=CookingValidatorCompat(),
        metadata=cooking_metadata,
    )

    # Register Manufacturing domain
    manufacturing_metadata = DomainMetadata(
        name="manufacturing",
        display_name="Manufacturing & Hardware Production",
        description="Domain for OKH/OKW manufacturing capability matching",
        version=get_version(),
        status=DomainStatus.ACTIVE,
        supported_input_types={"okh", "okw"},
        supported_output_types={"supply_tree", "manufacturing_plan"},
        documentation_url="https://docs.ohm.org/domains/manufacturing",
        maintainer="OHM Manufacturing Team",
    )

    DomainRegistry.register_domain(
        domain_name="manufacturing",
        extractor=OKHExtractor(),
        matcher=OKHMatcher(),
        validator=ManufacturingOKHValidator(),
        metadata=manufacturing_metadata,
    )


async def cleanup_resources():
    """Cleanup resources on shutdown"""
    try:
        logger.info("Cleaning up resources")

        # Clean shutdown removes the marker (#544): uvicorn reaches this on
        # SIGTERM/SIGINT, so an operator-initiated restart or stop leaves no
        # marker behind. A `kill -9` skips this and the marker ages into
        # `stale` on its own, which is the point of the heartbeat. Its own
        # try/except so a failure here (the marker directory going away
        # mid-run, say) cannot skip the federation cleanup below it.
        try:
            from .services import storage_liveness

            await storage_liveness.stop()
        except Exception as e:  # noqa: BLE001
            logger.warning("Error stopping the storage liveness marker: %s", e)

        if settings.OHM_FEDERATION_ENABLED:
            from .federation.service import FederationService

            try:
                fed = await FederationService.get_instance()
                fed.stop_mdns()
                await fed.stop_sync_loop()
            except Exception:
                pass
    except Exception as e:
        logger.error("Error during cleanup", exc_info=True)


# Only run the app if this file is executed directly
if __name__ == "__main__":
    from src.config.settings import API_HOST, API_PORT, DEBUG

    uvicorn.run("main:app", host=API_HOST, port=API_PORT, reload=DEBUG)

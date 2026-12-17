"""
Base CLI framework for Open Hardware Manager

This module provides the foundation for all CLI commands, including:
- HTTP client management
- Service fallback handling
- Common utilities and error handling
- Configuration management
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from collections.abc import Awaitable, Callable
from typing import Any, Dict, Optional

import click
import httpx

from ..config import settings
from ..core.services.matching_service import MatchingService
from ..core.services.okh_service import OKHService
from ..core.services.okw_service import OKWService
from ..core.services.package_service import PackageService
from ..core.services.storage_service import StorageService

logger = logging.getLogger(__name__)


async def ensure_domains_registered() -> None:
    """Ensure domains are registered when using direct service calls in CLI mode."""
    from ..core.domains.cooking.extractors import CookingExtractor
    from ..core.domains.cooking.matchers import CookingMatcher
    from ..core.domains.cooking.validation.compatibility import CookingValidatorCompat
    from ..core.domains.manufacturing.okh_extractor import OKHExtractor
    from ..core.domains.manufacturing.okh_matcher import OKHMatcher
    from ..core.domains.manufacturing.validation.okh_validator import (
        ManufacturingOKHValidator,
    )
    from ..core.registry.domain_registry import (
        DomainMetadata,
        DomainRegistry,
        DomainStatus,
    )
    from ..core.version import get_version

    # Check if domains are already registered
    registered_domains = DomainRegistry.get_registered_domains()
    if len(registered_domains) > 0:
        # Domains already registered, skip
        return

    logger.info("Registering domains for CLI direct service mode...")

    try:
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

        logger.info("Successfully registered domains for CLI direct service mode")
    except Exception as e:
        logger.warning(f"Failed to register domains for CLI mode: {e}")
        # Don't raise - allow commands to continue, they may work without domains


class CLIConfig:
    """CLI configuration management with LLM support"""

    def __init__(self) -> None:
        # Allow environment variable override
        # Check for OME_SERVER_URL first, then construct from API_HOST and API_PORT
        if "OME_SERVER_URL" in os.environ:
            default_server_url = os.getenv("OME_SERVER_URL")
        else:
            # Use API_HOST and API_PORT from settings to match server configuration
            from src.config.settings import API_HOST, API_PORT

            # Convert 0.0.0.0 to localhost for CLI connections
            host = "localhost" if API_HOST == "0.0.0.0" else API_HOST
            default_server_url = f"http://{host}:{API_PORT}"
        self.server_url = default_server_url
        self.timeout = 120.0
        self.retry_attempts = 3
        self.verbose = False

        # LLM configuration
        self.llm_config = {
            "use_llm": False,
            "llm_provider": "anthropic",
            "llm_model": None,
            "quality_level": "professional",
            "strict_mode": False,
        }

    @classmethod
    def from_settings(cls) -> "CLIConfig":
        """Create config from application settings"""
        config = cls()
        # You can add settings-based configuration here
        return config

    def update_llm_config(self, **kwargs: Any) -> None:
        """Merge keys into the in-memory LLM option dict."""
        self.llm_config.update(kwargs)

    def get_llm_provider(self) -> str:
        """Get current LLM provider"""
        return self.llm_config.get("llm_provider", "anthropic")

    def get_llm_model(self) -> Optional[str]:
        """Get current LLM model"""
        return self.llm_config.get("llm_model")

    def is_llm_enabled(self) -> bool:
        """Check if LLM is enabled"""
        return self.llm_config.get("use_llm", False)


def auth_headers() -> Dict[str, str]:
    """The bearer header for ``OHM_API_KEY``, or none when it isn't set."""
    token = os.getenv("OHM_API_KEY")
    return {"Authorization": f"Bearer {token}"} if token else {}


class APIClient:
    """HTTP client for communicating with FastAPI server"""

    def __init__(self, config: CLIConfig) -> None:
        self.config = config
        self.base_url = f"{config.server_url}/v1"  # Use /v1 API prefix

    @asynccontextmanager
    async def get_client(self):
        """Get HTTP client with proper configuration"""
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.config.timeout,
            follow_redirects=True,
            headers=auth_headers(),
        ) as client:
            yield client

    async def request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make HTTP request with error handling"""
        full_url = f"{self.base_url}{endpoint}"
        logger.debug(f"Making {method} request to {full_url}")

        async with self.get_client() as client:
            try:
                response = await client.request(
                    method=method, url=endpoint, json=json_data, params=params
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                error_detail = "Unknown error"
                try:
                    error_data = e.response.json()
                    error_detail = error_data.get("detail", str(e))
                except:
                    error_detail = e.response.text or str(e)

                logger.debug(
                    f"HTTP error {e.response.status_code} from {full_url}: {error_detail}"
                )
                raise click.ClickException(
                    f"API Error ({e.response.status_code}): {error_detail}"
                )
            except httpx.ConnectError as e:
                logger.debug(f"Connection error to {full_url}: {e}")
                raise click.ClickException(
                    f"Could not connect to server at {self.config.server_url}"
                )
            except httpx.TimeoutException as e:
                logger.debug(f"Timeout error to {full_url}: {e}")
                raise click.ClickException(
                    f"Request timed out after {self.config.timeout}s"
                )
            except Exception as e:
                logger.debug(f"Unexpected error to {full_url}: {e}", exc_info=True)
                exc_detail = str(e) or f"<{type(e).__name__}>"
                raise click.ClickException(
                    f"Unexpected error ({type(e).__name__}): {exc_detail}"
                )

    async def upload_file(
        self,
        method: str,
        endpoint: str,
        file_path: str,
        file_field_name: str = "file",
        form_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make HTTP request with file upload"""
        async with self.get_client() as client:
            try:
                # Prepare form data
                files = {file_field_name: open(file_path, "rb")}
                data = form_data or {}

                response = await client.request(
                    method=method, url=endpoint, files=files, data=data
                )
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                try:
                    error_data = e.response.json()
                    error_detail = error_data.get("detail", str(e))
                except:
                    error_detail = e.response.text or str(e)

                raise click.ClickException(
                    f"API Error ({e.response.status_code}): {error_detail}"
                )
            except httpx.ConnectError:
                raise click.ClickException(
                    f"Could not connect to server at {self.config.server_url}"
                )
            except httpx.TimeoutException:
                raise click.ClickException(
                    f"Request timed out after {self.config.timeout}s"
                )
            except Exception as e:
                exc_detail = str(e) or f"<{type(e).__name__}>"
                raise click.ClickException(
                    f"Unexpected error ({type(e).__name__}): {exc_detail}"
                )
            finally:
                # Ensure file is closed
                if "files" in locals():
                    for file_obj in files.values():
                        if hasattr(file_obj, "close"):
                            file_obj.close()


class ServiceFallback:
    """Fallback to direct service calls when server is unavailable"""

    def __init__(self) -> None:
        self._services: Dict[str, Any] = {}

    async def get_package_service(self) -> PackageService:
        """Get package service instance"""
        if "package_service" not in self._services:
            self._services["package_service"] = await PackageService.get_instance()
        return self._services["package_service"]

    async def get_okh_service(self) -> OKHService:
        """Get OKH service instance"""
        if "okh_service" not in self._services:
            self._services["okh_service"] = await OKHService.get_instance()
        return self._services["okh_service"]

    async def get_okw_service(self) -> OKWService:
        """Get OKW service instance"""
        if "okw_service" not in self._services:
            self._services["okw_service"] = await OKWService.get_instance()
        return self._services["okw_service"]

    async def get_storage_service(self) -> StorageService:
        """Get storage service instance"""
        if "storage_service" not in self._services:
            storage_service = await StorageService.get_instance()
            await storage_service.configure(settings.STORAGE_CONFIG)
            self._services["storage_service"] = storage_service
        return self._services["storage_service"]

    async def get_matching_service(self) -> MatchingService:
        """Get matching service instance"""
        if "matching_service" not in self._services:
            self._services["matching_service"] = await MatchingService.get_instance()
        return self._services["matching_service"]


class CLIContext:
    """Context object passed to all CLI commands with LLM support"""

    def __init__(self, config: CLIConfig) -> None:
        self.config = config
        self.api_client = APIClient(config)
        self.service_fallback = ServiceFallback()
        self.verbose = config.verbose
        self.output_format = "text"

        # LLM configuration
        self.llm_config = config.llm_config.copy()

        # Performance tracking
        self.start_time = None
        self.command_name = None

    def log(self, message: str, level: str = "info") -> None:
        """Log message with appropriate level.

        When output_format is 'json' all non-error messages are routed to stderr
        so that stdout remains a clean JSON stream that can be captured with >.
        """
        if self.verbose or level in ["error", "warning", "success"]:
            json_mode = self.output_format == "json"
            if level == "error":
                click.echo(f"❌ {message}", err=True)
            elif level == "warning":
                click.echo(f"⚠️  {message}", err=True)
            elif level == "success":
                click.echo(f"✅ {message}", err=json_mode)
            else:
                click.echo(f"ℹ️  {message}", err=json_mode)

    def update_llm_config(self, **kwargs: Any) -> None:
        """Update LLM flags on this context and the underlying :class:`CLIConfig`."""
        self.llm_config.update(kwargs)
        self.config.update_llm_config(**kwargs)

    def is_llm_enabled(self) -> bool:
        """Check if LLM is enabled"""
        return self.llm_config.get("use_llm", False)

    def get_llm_provider(self) -> str:
        """Get current LLM provider"""
        return self.llm_config.get("llm_provider", "anthropic")

    def get_llm_model(self) -> Optional[str]:
        """Get current LLM model"""
        return self.llm_config.get("llm_model")

    def get_quality_level(self) -> str:
        """Get current quality level"""
        return self.llm_config.get("quality_level", "professional")

    def is_strict_mode(self) -> bool:
        """Check if strict mode is enabled"""
        return self.llm_config.get("strict_mode", False)

    def start_command_tracking(self, command_name: str) -> None:
        """Start tracking command execution."""
        self.command_name = command_name
        self.start_time = datetime.now()
        if self.verbose:
            self.log(f"Starting {command_name} command", "info")

    def end_command_tracking(self) -> None:
        """End tracking command execution."""
        if self.start_time and self.verbose:
            execution_time = (datetime.now() - self.start_time).total_seconds()
            self.log(
                f"Command {self.command_name} completed in {execution_time:.2f} seconds",
                "success",
            )

    async def cleanup(self) -> None:
        """Release singleton services and short-lived resources after a command."""
        try:
            # Always log cleanup start (not just in verbose mode) for debugging
            logger.info("CLIContext.cleanup() called")
            if self.verbose:
                self.log("Starting cleanup...", "info")

            # Clean up all singleton services that might have been created
            services_to_cleanup = []

            # PackageService - may have FileResolver with aiohttp sessions
            try:
                from ..core.services.package_service import PackageService

                package_service = PackageService._instance
                if package_service:
                    if self.verbose:
                        self.log(
                            f"Found PackageService instance: {package_service}", "debug"
                        )
                    if hasattr(package_service, "cleanup"):
                        services_to_cleanup.append(("PackageService", package_service))
                    else:
                        if self.verbose:
                            self.log(
                                "PackageService found but has no cleanup method",
                                "warning",
                            )
                else:
                    if self.verbose:
                        self.log("No PackageService instance found", "debug")
            except Exception as e:
                if self.verbose:
                    self.log(f"Error checking PackageService: {e}", "debug")
                pass  # Service not used or not available

            # OKHService - may have dependencies with aiohttp sessions
            try:
                from ..core.services.okh_service import OKHService

                # OKHService uses BaseService which tracks instances
                if hasattr(OKHService, "_instances"):
                    for service_name, service_instance in OKHService._instances.items():
                        if hasattr(service_instance, "cleanup"):
                            services_to_cleanup.append(
                                (f"OKHService({service_name})", service_instance)
                            )
            except Exception:
                pass

            # OKWService - may have dependencies
            try:
                from ..core.services.okw_service import OKWService

                if hasattr(OKWService, "_instances"):
                    for service_name, service_instance in OKWService._instances.items():
                        if hasattr(service_instance, "cleanup"):
                            services_to_cleanup.append(
                                (f"OKWService({service_name})", service_instance)
                            )
            except Exception:
                pass

            # MatchingService - singleton
            try:
                from ..core.services.matching_service import MatchingService

                matching_service = MatchingService._instance
                if matching_service and hasattr(matching_service, "cleanup"):
                    services_to_cleanup.append(("MatchingService", matching_service))
            except Exception:
                pass

            # StorageService - singleton
            try:
                from ..core.services.storage_service import StorageService

                storage_service = StorageService._instance
                if storage_service:
                    if self.verbose:
                        self.log(
                            f"Found StorageService instance (configured={storage_service._configured})",
                            "debug",
                        )
                    if hasattr(storage_service, "cleanup"):
                        services_to_cleanup.append(("StorageService", storage_service))
                    else:
                        if self.verbose:
                            self.log(
                                "StorageService found but has no cleanup method",
                                "warning",
                            )
                else:
                    if self.verbose:
                        self.log("No StorageService instance found", "debug")
            except Exception as e:
                if self.verbose:
                    self.log(f"Error checking StorageService: {e}", "debug")
                pass

            # Clean up package service from service_fallback if it exists
            if (
                hasattr(self.service_fallback, "_services")
                and "package_service" in self.service_fallback._services
            ):
                package_service = self.service_fallback._services["package_service"]
                if package_service and hasattr(package_service, "cleanup"):
                    if ("PackageService", package_service) not in [
                        (n, s) for n, s in services_to_cleanup
                    ]:
                        services_to_cleanup.append(
                            ("PackageService (fallback)", package_service)
                        )

            # Clean up all services
            for service_name, service in services_to_cleanup:
                try:
                    if self.verbose:
                        self.log(f"Cleaning up {service_name}...", "info")
                    # Ensure cleanup completes before moving on
                    await service.cleanup()
                    # Small delay to let cleanup operations complete
                    import asyncio

                    await asyncio.sleep(0.05)
                except Exception as e:
                    if self.verbose:
                        self.log(
                            f"Warning: Error cleaning up {service_name}: {e}", "warning"
                        )

            # Give a delay to allow any pending operations to complete
            # This is important for aiohttp sessions to close properly
            # Azure storage provider needs extra time for aiohttp sessions to close
            import asyncio

            await asyncio.sleep(0.5)  # Increased wait time

            # Force garbage collection to find any unreferenced sessions
            try:
                import gc

                gc.collect()
                # Small additional delay to let GC'd sessions close
                await asyncio.sleep(0.2)
            except Exception:
                pass  # Ignore any errors in final cleanup

            if self.verbose:
                self.log("Cleanup completed", "info")
        except Exception as e:
            if self.verbose:
                self.log(f"Warning: Error during cleanup: {e}", "warning")


class SmartCommand:
    """Base class for commands that can use HTTP or direct service calls"""

    def __init__(self, ctx: CLIContext) -> None:
        self.ctx = ctx

    async def execute_with_fallback(
        self,
        http_operation: Callable[[], Awaitable[Any]],
        fallback_operation: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Try ``http_operation``; on connection errors run ``fallback_operation``."""
        try:
            # Try HTTP first
            self.ctx.log(
                f"Attempting to connect to server at {self.ctx.config.server_url}...",
                "info",
            )
            result = await http_operation()
            self.ctx.log("Connected to server successfully", "success")
            return result
        except (httpx.ConnectError, httpx.TimeoutException, httpx.NetworkError) as e:
            # Connection-related errors - fallback to direct service calls
            error_msg = str(e)
            # Check if this is an intentional fallback (e.g., for local files)
            if (
                "Use fallback" in error_msg
                or "local facility file" in error_msg.lower()
            ):
                self.ctx.log(
                    "Using direct service calls (required for local files)...", "info"
                )
            else:
                if self.ctx.verbose:
                    self.ctx.log(
                        f"Connection error details: {type(e).__name__}: {e}", "debug"
                    )
                self.ctx.log(
                    "Server unavailable, using direct service calls...", "warning"
                )
            # Ensure domains are registered before using direct services
            await ensure_domains_registered()
            return await fallback_operation()
        except httpx.HTTPStatusError as e:
            # HTTP errors (4xx, 5xx) - these mean server is available but request failed
            # Don't fallback, re-raise the error
            if self.ctx.verbose:
                self.ctx.log(
                    f"HTTP error {e.response.status_code}: {e.response.text}", "debug"
                )
            raise click.ClickException(
                f"API Error ({e.response.status_code}): {e.response.text}"
            )
        except click.ClickException as e:
            # Check if ClickException is actually a connection error
            # (APIClient converts connection errors to ClickException)
            error_msg = str(e).lower()
            if any(
                keyword in error_msg
                for keyword in [
                    "connection",
                    "connect",
                    "timeout",
                    "unreachable",
                    "refused",
                    "network",
                    "dns",
                    "could not connect",
                ]
            ):
                # This is a connection error wrapped in ClickException - fallback
                if self.ctx.verbose:
                    self.ctx.log(f"Connection error (ClickException): {e}", "debug")
                self.ctx.log(
                    "Server unavailable, using direct service calls...", "warning"
                )
                # Ensure domains are registered before using direct services
                await ensure_domains_registered()
                return await fallback_operation()
            else:
                # Other ClickExceptions should be re-raised as-is
                raise
        except Exception as e:
            # For other exceptions, check if it's a connection-related error message
            error_msg = str(e).lower()
            if any(
                keyword in error_msg
                for keyword in [
                    "connection",
                    "connect",
                    "timeout",
                    "unreachable",
                    "refused",
                    "network",
                    "dns",
                ]
            ):
                # Fallback to direct service calls
                if self.ctx.verbose:
                    self.ctx.log(
                        f"Connection error (Exception): {type(e).__name__}: {e}",
                        "debug",
                    )
                self.ctx.log(
                    "Server unavailable, using direct service calls...", "warning"
                )
                # Ensure domains are registered before using direct services
                await ensure_domains_registered()
                return await fallback_operation()
            else:
                # Re-raise other errors
                raise e


def format_json_output(data: Dict[str, Any], pretty: bool = True) -> str:
    """Format data as JSON output"""
    if pretty:
        return json.dumps(data, indent=2, default=str)
    else:
        return json.dumps(data, default=str)


def format_table_output(data: list[dict[str, Any]], headers: list[str]) -> str:
    """Format data as table output"""
    if not data:
        return "No data available"

    # Simple table formatting
    result = []
    result.append(" | ".join(headers))
    result.append("-" * (len(" | ".join(headers))))

    for row in data:
        result.append(" | ".join(str(row.get(h, "")) for h in headers))

    return "\n".join(result)


def confirm_action(message: str, default: bool = False) -> bool:
    """Ask for user confirmation"""
    return click.confirm(message, default=default)


def echo_success(message: str) -> None:
    """Echo success message."""
    click.echo(f"✅ {message}")


def echo_error(message: str) -> None:
    """Echo error message."""
    click.echo(f"❌ {message}", err=True)


def echo_warning(message: str) -> None:
    """Echo warning message."""
    click.echo(f"⚠️  {message}", err=True)


def echo_info(message: str) -> None:
    """Echo info message."""
    click.echo(f"ℹ️  {message}")


def format_llm_output(data: Dict[str, Any], cli_ctx: CLIContext) -> str:
    """Format output with LLM-specific information"""
    if cli_ctx.is_llm_enabled():
        llm_info = {
            "llm_provider": cli_ctx.get_llm_provider(),
            "llm_model": cli_ctx.get_llm_model(),
            "quality_level": cli_ctx.get_quality_level(),
            "strict_mode": cli_ctx.is_strict_mode(),
        }
        data["llm_info"] = llm_info

    return format_json_output(data, pretty=True)


def create_llm_request_data(
    cli_ctx: CLIContext, base_data: Dict[str, Any]
) -> Dict[str, Any]:
    """Create request data with LLM configuration"""
    request_data = base_data.copy()

    if cli_ctx.is_llm_enabled():
        request_data.update(
            {
                "use_llm": True,
                "llm_provider": cli_ctx.get_llm_provider(),
                "llm_model": cli_ctx.get_llm_model(),
                "quality_level": cli_ctx.get_quality_level(),
                "strict_mode": cli_ctx.is_strict_mode(),
            }
        )

    return request_data


def log_llm_usage(
    cli_ctx: CLIContext, operation: str, cost: Optional[float] = None
) -> None:
    """Log LLM usage when verbose mode is on."""
    if cli_ctx.is_llm_enabled() and cli_ctx.verbose:
        provider = cli_ctx.get_llm_provider()
        model = cli_ctx.get_llm_model() or "default"
        quality = cli_ctx.get_quality_level()

        log_msg = f"LLM {operation} using {provider}/{model} (quality: {quality})"
        if cost:
            log_msg += f" (cost: ${cost:.4f})"

        cli_ctx.log(log_msg, "info")


# Global CLI configuration
cli_config = CLIConfig.from_settings()

"""
API middleware for request tracking, logging, and standardization.

This module provides middleware components for consistent request handling,
logging, and performance monitoring across all API endpoints.
"""

import hmac
import os
import time
import uuid

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp, Receive, Scope, Send
from uvicorn.middleware.proxy_headers import _TrustedHosts

from src.config.proxy_trust import forwarded_allow_ips, website_proxy_secret

from ..auth.refusals import RefusalReason
from ..utils.logging import get_logger
from .account_attempts import note_reason, record_attempt
from .constants.headers import (
    HEADER_PROCESSING_TIME,
    HEADER_REQUEST_ID,
    HEADER_WEBSITE_FORWARDED_FOR,
    HEADER_WEBSITE_SECRET,
)

# Set up logging
logger = get_logger(__name__)


def _route_of(request: Request) -> str:
    """The route that answered, such as ``/v1/api/okh/{id}``.

    Not the address asked for: the metrics would then list every account and job
    ID, and a scanner could fill them with addresses that do not exist.
    """
    route = request.scope.get("route")
    if route is None:
        return "(no route)"
    return f"{request.scope.get('root_path', '')}{route.path}"


class WebsiteVisitorMiddleware:
    """Give a request that came through the website its visitor's address (#746).

    The website passes on the ``X-Forwarded-For`` it received, with the secret
    that only it and this API hold. The visitor is then found by the same rules
    as for any other proxy (src/config/proxy_trust.py).
    """

    def __init__(self, app: ASGIApp):
        self.app = app
        self.secret = website_proxy_secret().encode()
        self.trusted_hosts = _TrustedHosts(forwarded_allow_ips())
        self.warned = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            self._identify_visitor(scope)
        await self.app(scope, receive, send)

    def _identify_visitor(self, scope: Scope) -> None:
        headers = dict(scope["headers"])
        sent_secret = headers.pop(HEADER_WEBSITE_SECRET.lower().encode(), None)
        if sent_secret is None:
            return
        # Taken out so that nothing further in can log it.
        scope["headers"] = [
            (name, value)
            for name, value in scope["headers"]
            if name != HEADER_WEBSITE_SECRET.lower().encode()
        ]

        if not self.secret or not hmac.compare_digest(sent_secret, self.secret):
            if not self.warned:
                self.warned = True
                logger.warning(
                    "A request carried a website secret that does not match this "
                    "node's OHM_PROXY_SECRET. If it came from your website, set the "
                    "same value on both: until then its visitors share request "
                    "limits. Logged once per process."
                )
            return

        forwarded_for = headers.get(HEADER_WEBSITE_FORWARDED_FOR.lower().encode())
        if forwarded_for:
            scope["client"] = self.trusted_hosts.get_trusted_client_address(
                forwarded_for.decode("latin1")
            )


class RequestTrackingMiddleware(BaseHTTPMiddleware):
    """Middleware for tracking requests with unique IDs and performance metrics."""

    def __init__(self, app, metrics_tracker=None):
        super().__init__(app)
        self.metrics_tracker = metrics_tracker

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Process request with tracking and metrics."""
        # Generate unique request ID
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id

        # Start timing
        start_time = time.time()

        # Log request start
        logger.info(
            f"Request started: {request.method} {request.url.path}",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": str(request.url.path),
                "query_params": dict(request.query_params),
                "client_ip": request.client.host if request.client else None,
                "user_agent": request.headers.get("user-agent"),
                "content_type": request.headers.get("content-type"),
                "content_length": request.headers.get("content-length"),
            },
        )

        # Track request start in metrics
        if self.metrics_tracker:
            self.metrics_tracker.start_request(request_id, request.method)

        try:
            # Process request
            response = await call_next(request)

            # Calculate processing time
            processing_time = time.time() - start_time

            # Log successful response
            logger.info(
                f"Request completed: {request.method} {request.url.path} - {response.status_code}",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": str(request.url.path),
                    "status_code": response.status_code,
                    "processing_time": processing_time,
                    "response_size": response.headers.get("content-length"),
                },
            )

            record_attempt(request, response.status_code)

            # Track successful request in metrics
            if self.metrics_tracker:
                self.metrics_tracker.end_request(
                    request_id,
                    _route_of(request),
                    success=True,
                    status_code=response.status_code,
                    processing_time=processing_time,
                )

            # Add request ID to response headers
            response.headers[HEADER_REQUEST_ID] = request_id
            response.headers[HEADER_PROCESSING_TIME] = str(processing_time)

            return response

        except Exception as e:
            # Calculate processing time
            processing_time = time.time() - start_time

            # Log error
            logger.error(
                f"Request failed: {request.method} {request.url.path} - {str(e)}",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": str(request.url.path),
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "processing_time": processing_time,
                },
                exc_info=True,
            )

            record_attempt(request, status.HTTP_500_INTERNAL_SERVER_ERROR)

            # Track failed request in metrics
            if self.metrics_tracker:
                self.metrics_tracker.end_request(
                    request_id,
                    _route_of(request),
                    success=False,
                    status_code=500,
                    processing_time=processing_time,
                    error=str(e),
                )

            # Re-raise the exception
            raise


class LLMRequestMiddleware(BaseHTTPMiddleware):
    """Middleware for tracking LLM-specific requests and costs."""

    def __init__(self, app, metrics_tracker=None):
        super().__init__(app)
        self.metrics_tracker = metrics_tracker

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Process request with LLM tracking."""
        # Check if this is an LLM request
        is_llm_request = self._is_llm_request(request)

        if is_llm_request:
            # Extract LLM parameters
            llm_params = self._extract_llm_params(request)

            # Log LLM request start
            logger.info(
                f"LLM request started: {request.method} {request.url.path}",
                extra={
                    "request_id": getattr(request.state, "request_id", None),
                    "llm_provider": llm_params.get("provider"),
                    "llm_model": llm_params.get("model"),
                    "llm_temperature": llm_params.get("temperature"),
                    "llm_max_tokens": llm_params.get("max_tokens"),
                },
            )

            # Track LLM request start
            if self.metrics_tracker:
                self.metrics_tracker.start_llm_request(
                    request_id=getattr(request.state, "request_id", None),
                    provider=llm_params.get("provider"),
                    model=llm_params.get("model"),
                )

        # Process request
        response = await call_next(request)

        if is_llm_request:
            # Extract LLM response data
            llm_response_data = self._extract_llm_response_data(response)

            # Log LLM request completion
            logger.info(
                f"LLM request completed: {request.method} {request.url.path}",
                extra={
                    "request_id": getattr(request.state, "request_id", None),
                    "llm_cost": llm_response_data.get("cost"),
                    "llm_tokens_used": llm_response_data.get("tokens_used"),
                    "llm_processing_time": llm_response_data.get("processing_time"),
                },
            )

            # Track LLM request completion
            if self.metrics_tracker:
                self.metrics_tracker.end_llm_request(
                    request_id=getattr(request.state, "request_id", None),
                    cost=llm_response_data.get("cost"),
                    tokens_used=llm_response_data.get("tokens_used"),
                    processing_time=llm_response_data.get("processing_time"),
                )

        return response

    def _is_llm_request(self, request: Request) -> bool:
        """Check if this is an LLM request."""
        # Check for LLM parameters in query params
        if request.query_params.get("use_llm") == "true":
            return True

        # Check for LLM parameters in request body (for POST requests)
        if request.method == "POST":
            content_type = request.headers.get("content-type", "")
            if "application/json" in content_type:
                # Note: We can't read the body here without consuming it
                # This is a limitation of middleware - we'll handle this in the route handlers
                pass

        return False

    def _extract_llm_params(self, request: Request) -> dict:
        """Extract LLM parameters from request."""
        return {
            "provider": request.query_params.get("llm_provider"),
            "model": request.query_params.get("llm_model"),
            "temperature": request.query_params.get("llm_temperature"),
            "max_tokens": request.query_params.get("llm_max_tokens"),
        }

    def _extract_llm_response_data(self, response: Response) -> dict:
        """Extract LLM response data from response headers."""
        return {
            "cost": response.headers.get("X-LLM-Cost"),
            "tokens_used": response.headers.get("X-LLM-Tokens"),
            "processing_time": response.headers.get("X-LLM-Processing-Time"),
        }


#: One year, the value browsers require before a host is eligible for
#: preloading. Not preloaded here: preload lists are effectively irreversible
#: and removal takes months, so it is a decision an operator makes about their
#: own domain rather than one a framework makes for them.
HSTS_MAX_AGE_SECONDS = 31_536_000

#: Who may read this API's responses from a browser.
#:
#: A wildcard is right for a public catalogue — the anonymous surface is a
#: catalogue of open hardware designs, published so anyone can build on them,
#: and refusing a browser the ability to read it would defeat the point. It is
#: not a credential leak either: no Access-Control-Allow-Credentials is sent,
#: so third-party script can neither read a viewer's sessionStorage nor make a
#: request carrying their token.
#:
#: What was wrong was that nobody had decided it. A node that is not a public
#: catalogue sets OHM_CORS_ALLOW_ORIGIN to its own origin.
DEFAULT_CORS_ALLOW_ORIGIN = "*"


def cors_allow_origin() -> str:
    """The origin allowed to read responses, from config."""
    return os.getenv("OHM_CORS_ALLOW_ORIGIN") or DEFAULT_CORS_ALLOW_ORIGIN


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware for adding security headers to responses."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Add security headers to response."""
        response = await call_next(request)

        # Add security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=()"
        )

        # HSTS on secure origins only. Sending it over plain HTTP is ignored by
        # browsers, and sending it in local development would pin localhost to
        # https for a year on the developer's own machine — a genuinely painful
        # thing to undo, and the reason this is conditional rather than constant.
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = (
                f"max-age={HSTS_MAX_AGE_SECONDS}; includeSubDomains"
            )

        # Add CORS headers if not already present
        if "Access-Control-Allow-Origin" not in response.headers:
            response.headers["Access-Control-Allow-Origin"] = cors_allow_origin()

        return response


#: Paths where a burst of requests is an attack rather than a busy user, mapped
#: to their own per-minute budget. Recovery redemption is the case that matters:
#: it takes a bearer secret and hands back a working credential.
#:
#: Guessing is not what this defends against — a recovery code is 256 bits of
#: CSPRNG output, so a rate limit is not what stands between an attacker and a
#: correct guess, and saying otherwise would be security theatre. What this
#: bounds is the cost of someone hammering the endpoint, and it makes a
#: sustained attempt visible in the logs instead of lost inside the
#: general allowance shared with page loads.
SENSITIVE_PATH_LIMITS = {
    "/v1/api/identity/recover": 5,
    "/v1/api/identity/register": 10,
    "/v1/api/identity/setup-links/check": 10,
    "/v1/api/identity/setup-links/use": 10,
    # Password guessing is a real surface. Five a minute per address, plus a
    # per-username slowdown in the sign-in service.
    "/v1/api/identity/login": 5,
    # It asks for the current password, so it can be guessed at too.
    "/v1/api/identity/password": 5,
    "/v1/api/identity/admin/unlock": 5,
}


class RateLimitingMiddleware(BaseHTTPMiddleware):
    """Middleware for basic rate limiting."""

    def __init__(self, app, requests_per_minute: int = 60):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        # Per-process, and deliberately so for now: with N workers the
        # effective budget is N x requests_per_minute, which is loose but
        # bounded, and the counters cost nothing. That is adequate while this
        # is a coarse abuse brake. It is NOT adequate for anything that must
        # count exactly — a login or recovery-code attempt limit needs shared
        # state (#414), because N chances per window instead of one is the
        # difference between a guessing limit and a suggestion.
        self.request_counts = {}

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Apply rate limiting to requests."""
        # Federation has its own per-peer digest limiter; do not share the
        # generic IP budget (one sync may fetch many /records).
        if request.url.path.startswith("/v1/api/federation/"):
            return await call_next(request)

        # Trustworthy only because the proxy trust set is now specific:
        # uvicorn rewrites request.client from X-Forwarded-For when the peer is
        # trusted and ignores the header when it is not. While that set was "*"
        # this value was whatever the caller claimed, so a fresh address per
        # request bought an unlimited budget. See src/config/proxy_trust.py.
        client_ip = request.client.host if request.client else "unknown"

        # Sensitive paths get their own, much smaller budget, counted in their
        # own namespace so ordinary browsing cannot exhaust it and a burst of
        # attempts cannot hide inside the generic allowance.
        limit = self.requests_per_minute
        bucket = client_ip
        for prefix, sensitive_limit in SENSITIVE_PATH_LIMITS.items():
            if request.url.path.startswith(prefix):
                limit = sensitive_limit
                bucket = f"{prefix}|{client_ip}"
                break

        current_time = time.time()

        # Clean old entries (older than 1 minute)
        self.request_counts = {
            ip: count
            for ip, count in self.request_counts.items()
            if current_time - count["last_reset"] < 60
        }

        # Check rate limit
        if bucket in self.request_counts:
            if self.request_counts[bucket]["count"] >= limit:
                logger.warning(
                    "Rate limit exceeded",
                    extra={
                        "client_ip": client_ip,
                        "limit": limit,
                        "path": request.url.path,
                    },
                )

                # Return a direct response instead of raising from middleware.
                # Raising here can be wrapped in ExceptionGroup by the middleware
                # stack and surfaced as 500 in some execution paths.
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit exceeded. Please try again later.",
                        "reason": note_reason(request, RefusalReason.RATE_LIMITED),
                    },
                    headers={"Retry-After": "60"},
                )

            self.request_counts[bucket]["count"] += 1
        else:
            self.request_counts[bucket] = {"count": 1, "last_reset": current_time}

        return await call_next(request)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for detailed request/response logging."""

    def __init__(self, app, log_requests: bool = True, log_responses: bool = False):
        super().__init__(app)
        self.log_requests = log_requests
        self.log_responses = log_responses

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Log request and response details."""
        request_id = getattr(request.state, "request_id", None)

        if self.log_requests:
            # Log request details
            request_data = {
                "method": request.method,
                "url": str(request.url),
                "headers": dict(request.headers),
                "query_params": dict(request.query_params),
                "path_params": dict(request.path_params),
            }

            logger.debug(
                f"Request details for {request_id}",
                extra={"request_id": request_id, "request_data": request_data},
            )

        # Process request
        response = await call_next(request)

        if self.log_responses:
            # Log response details
            response_data = {
                "status_code": response.status_code,
                "headers": dict(response.headers),
            }

            logger.debug(
                f"Response details for {request_id}",
                extra={"request_id": request_id, "response_data": response_data},
            )

        return response


def setup_api_middleware(app, metrics_tracker=None):
    """
    Set up all API middleware components.

    Args:
        app: FastAPI application instance
        metrics_tracker: Metrics tracker instance
    """
    # Add middleware in reverse order (last added is first executed)

    # Security headers (first to execute)
    app.add_middleware(SecurityHeadersMiddleware)

    # Rate limiting — mounted only where it defends something.
    #
    # It is an abuse brake for a public deployment, and outside one it is a
    # constraint the test suite has to fight: the integration suite registers
    # more accounts in a minute than a real visitor ever would, from a single
    # address, and tripped the tighter budget on /identity/register. Making
    # every future test that registers ration itself against a production
    # defence is the wrong trade.
    #
    # The switch is here rather than inside dispatch() on purpose, so a test
    # that mounts the middleware itself still exercises it — which is how the
    # budgets are actually covered (tests/unit/test_sensitive_rate_limits.py).
    from src.config.schema import is_production_like
    from src.config.settings import ENVIRONMENT

    if is_production_like(ENVIRONMENT):
        # One page makes up to ten requests, and people in one building can share
        # an address. At 100, two people signing up together ran out.
        app.add_middleware(RateLimitingMiddleware, requests_per_minute=300)
    else:
        logger.info("Rate limiting disabled outside production-like environments")

    # Request logging (optional, for debugging)
    app.add_middleware(
        RequestLoggingMiddleware, log_requests=False, log_responses=False
    )

    # LLM request tracking
    app.add_middleware(LLMRequestMiddleware, metrics_tracker=metrics_tracker)

    # Request tracking (last to execute, first to be added)
    app.add_middleware(RequestTrackingMiddleware, metrics_tracker=metrics_tracker)

    # Outside the rest: they all log or count by the client address it corrects.
    app.add_middleware(WebsiteVisitorMiddleware)

    logger.info("API middleware setup completed")

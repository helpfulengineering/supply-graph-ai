import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from src.config.security_policy import allows_full_metadata_logging

#: What a log call may attach to a line with ``extra=``. Anything else is left
#: out, so that a new field is added here on purpose: a log outlives the request
#: and is read by people who were not party to it.
ALLOWED_FIELDS = (
    "request_id",
    "user_id",
    "trace_id",
    "endpoint",
    "method",
    "path",
    "status_code",
    "processing_time",
    "client_ip",
    "limit",
    "error_type",
    # Sign-up, sign-in and recovery attempts (api/account_attempts.py)
    "action",
    "outcome",
    "reason",
)

#: A username is part of the name its record is stored under, so a storage error
#: quotes it. The prefix is ``AUTH_USERNAME_INDEX_PREFIX``.
_USERNAME_RECORD = re.compile(r"(auth(?:/|%2F)usernames(?:/|%2F))[a-z0-9._-]+", re.I)


def _is_container_environment() -> bool:
    """Check if running in a container/cloud environment"""
    # Check for common container/cloud environment indicators
    return any(
        [
            os.getenv("K_SERVICE"),  # Google Cloud Run
            os.getenv("ECS_CONTAINER_METADATA_URI"),  # AWS ECS
            os.getenv("WEBSITE_INSTANCE_ID"),  # Azure App Service
            os.getenv("CONTAINER_NAME"),  # Generic container
            os.path.exists("/.dockerenv"),  # Docker container
            os.getenv("KUBERNETES_SERVICE_HOST"),  # Kubernetes
        ]
    )


def _get_severity(level: int) -> str:
    """Map Python log level to Cloud Logging severity"""
    # Cloud Logging severity levels: DEBUG, INFO, NOTICE, WARNING, ERROR, CRITICAL, ALERT, EMERGENCY
    mapping = {
        logging.DEBUG: "DEBUG",
        logging.INFO: "INFO",
        logging.WARNING: "WARNING",
        logging.ERROR: "ERROR",
        logging.CRITICAL: "CRITICAL",
    }
    return mapping.get(level, "INFO")


class StructuredLogFormatter(logging.Formatter):
    """Custom formatter for structured JSON logging compatible with Stackdriver/CloudWatch"""

    def __init__(self, service_name: Optional[str] = None):
        """Initialize formatter

        Args:
            service_name: Service name to include in logs (default: ``ohm-api``).
        """
        super().__init__()
        self.service_name = service_name or os.getenv("SERVICE_NAME", "ohm-api")
        self.is_container = _is_container_environment()

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON"""
        severity = _get_severity(record.levelno)

        log_data: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),  # UTC with Z suffix
            "severity": severity,  # Cloud Logging standard
            "level": record.levelname,  # Keep for backward compatibility
            "message": record.getMessage(),
            "service": self.service_name,
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Add trace ID if present (for distributed tracing)
        trace_id = getattr(record, "trace_id", None) or os.getenv("TRACE_ID")
        if trace_id:
            log_data["trace"] = trace_id

        for key in ALLOWED_FIELDS:
            value = getattr(record, key, None)
            if value is None:
                continue
            if key == "client_ip" and not allows_full_metadata_logging():
                continue
            log_data[key] = value

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = {
                "type": record.exc_info[0].__name__,
                "message": str(record.exc_info[1]),
                "traceback": self.formatException(record.exc_info),
            }

        return _USERNAME_RECORD.sub(r"\1[username]", json.dumps(log_data, default=str))


def _hide_client_address(record: logging.LogRecord) -> bool:
    """Take the caller's address out of the web server's own access line."""
    if isinstance(record.args, tuple) and not allows_full_metadata_logging():
        record.args = ("-", *record.args[1:])
    return True


def setup_logging(level: int = logging.INFO, log_file: str = None) -> None:
    """Setup logging configuration for cloud deployment

    In container/cloud environments, logs are only sent to stdout/stderr.
    File logging is only enabled in local development when log_file is specified
    and not running in a container.

    Args:
        level: Logging level (default: INFO). Can be integer or string (e.g., "INFO", "DEBUG").
        log_file: Optional path to log file (ignored in container environments)
    """
    # Convert string level to integer if needed
    if isinstance(level, str):
        level_str = level.upper()
        level = getattr(logging, level_str, logging.INFO)

    # Create root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Clear existing handlers
    root_logger.handlers = []

    # Determine if we're in a container environment
    is_container = _is_container_environment()

    # Always create console handler (stdout for info/debug, stderr for warnings/errors)
    # Cloud services ingest from stdout/stderr
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(StructuredLogFormatter())

    # Set level filter for console handler
    console_handler.setLevel(level)
    console_handler.addFilter(lambda record: record.levelno < logging.ERROR)

    # Route ERROR and CRITICAL to stderr, everything else to stdout
    error_handler = logging.StreamHandler(sys.stderr)
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(StructuredLogFormatter())

    root_logger.addHandler(console_handler)
    root_logger.addHandler(error_handler)
    logging.getLogger("uvicorn.access").addFilter(_hide_client_address)

    # Ensure logs are flushed immediately (important for Cloud Run)
    # Set unbuffered mode for stdout/stderr in container environments
    if is_container:
        (
            sys.stdout.reconfigure(line_buffering=True)
            if hasattr(sys.stdout, "reconfigure")
            else None
        )
        (
            sys.stderr.reconfigure(line_buffering=True)
            if hasattr(sys.stderr, "reconfigure")
            else None
        )

    # Only add file handler in local development (not in containers)
    # In containers, all logs should go to stdout/stderr for cloud log ingestion
    if log_file and not is_container:
        try:
            # Ensure log directory exists
            log_dir = os.path.dirname(log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir, exist_ok=True)

            file_handler = logging.FileHandler(log_file)
            file_handler.setFormatter(StructuredLogFormatter())
            file_handler.setLevel(level)
            root_logger.addHandler(file_handler)
        except (OSError, PermissionError) as e:
            # If file logging fails, log to console and continue
            root_logger.warning(
                f"Failed to setup file logging: {e}. Logging to console only."
            )
    elif log_file and is_container:
        # Log a warning that file logging is disabled in containers
        root_logger.info(
            "File logging disabled in container environment. Logs are sent to stdout/stderr."
        )


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance with the given name

    Args:
        name: Logger name (typically __name__)

    Returns:
        Logger instance
    """
    return logging.getLogger(name)

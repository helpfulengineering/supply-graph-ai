"""Shared HTTP header names used by API middleware/decorators."""

HEADER_REQUEST_ID = "X-Request-ID"
HEADER_PROCESSING_TIME = "X-Processing-Time"
HEADER_RATE_LIMIT_LIMIT = "X-RateLimit-Limit"
HEADER_RATE_LIMIT_REMAINING = "X-RateLimit-Remaining"
HEADER_RATE_LIMIT_RESET = "X-RateLimit-Reset"
# Sent by the website's /v1 proxy (frontend/src/lib/proxyHeaders.ts).
HEADER_WEBSITE_FORWARDED_FOR = "X-OHM-Forwarded-For"
HEADER_WEBSITE_SECRET = "X-OHM-Proxy-Secret"

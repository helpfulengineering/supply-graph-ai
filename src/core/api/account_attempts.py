"""One log line for every sign-up, sign-in and recovery attempt.

The request middleware marks the request and writes the line. Whatever refuses
the attempt in between notes its reason on the request.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from ..auth.refusals import Refusal, RefusalReason

logger = logging.getLogger(__name__)

_ACTIONS = {
    "/v1/api/identity/register": "sign_up",
    "/v1/api/identity/login": "sign_in",
    "/v1/api/identity/recover": "recovery",
}


def account_action(request: Request) -> Optional[str]:
    """What this request attempts, or None when it is not one of the three."""
    return _ACTIONS.get(request.url.path) if request.method == "POST" else None


def note_reason(request: Request, reason: RefusalReason) -> str:
    """Remember why this request failed. Returns the reason as it is sent."""
    request.state.refusal_reason = reason.value
    return reason.value


def log_attempt(request: Request, status_code: int) -> None:
    """Write the line, when the request was an attempt."""
    action = account_action(request)
    if action is None:
        return
    reason = getattr(request.state, "refusal_reason", None)
    level, outcome = logging.INFO, "refused"
    if status_code >= 500:
        level, outcome = logging.ERROR, "failed"
        reason = reason or RefusalReason.SERVER_FAULT.value
    elif status_code < 400:
        outcome = "succeeded"
    logger.log(
        level,
        f"Account attempt: {action} {outcome}" + (f" ({reason})" if reason else ""),
        extra={
            "request_id": request.state.request_id,
            "action": action,
            "outcome": outcome,
            "reason": reason,
            "status_code": status_code,
        },
    )


async def refusal_handler(request: Request, exc: Refusal) -> JSONResponse:
    return JSONResponse(
        {"detail": exc.detail, "reason": note_reason(request, exc.reason)},
        status_code=exc.status_code,
    )


async def invalid_request_handler(
    request: Request, exc: RequestValidationError
) -> Response:
    """FastAPI's own answer, with a reason when the request was an attempt."""
    if account_action(request) is None:
        return await request_validation_exception_handler(request, exc)
    return JSONResponse(
        {
            "detail": jsonable_encoder(exc.errors()),
            "reason": note_reason(request, RefusalReason.INVALID_REQUEST),
        },
        status_code=422,
    )

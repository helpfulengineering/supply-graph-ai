"""One log line for every sign-up, sign-in, recovery, password change and admin unlock.

The first three are counted too.

The request middleware records the attempt once it is over. Whatever refuses it
in between notes its reason on the request.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from ..auth.attempt_counts import AttemptCounts
from ..auth.refusals import Refusal, RefusalReason

logger = logging.getLogger(__name__)

_ACTIONS = {
    "/v1/api/identity/register": "sign_up",
    "/v1/api/identity/login": "sign_in",
    "/v1/api/identity/recover": "recovery",
    "/v1/api/identity/password": "password_change",
    "/v1/api/identity/admin/unlock": "admin_unlock",
}
# A node that reads the counts fails on an action it does not know, so adding one
# here would break an older version sharing the storage, or a roll-back to it.
_COUNTED = ("sign_up", "sign_in", "recovery")


COUNTS = AttemptCounts()
_saves: set[asyncio.Task] = set()


def account_action(request: Request) -> Optional[str]:
    """What this request attempts, or None when it is not an attempt."""
    return _ACTIONS.get(request.url.path) if request.method == "POST" else None


def note_reason(request: Request, reason: RefusalReason) -> str:
    """Remember why this request failed. Returns the reason as it is sent."""
    request.state.refusal_reason = reason.value
    return reason.value


def count(action: str, outcome: str, reason: Optional[str] = None) -> None:
    """Add one to today's numbers. Saved in the background: nobody waits for it."""
    COUNTS.add(action, outcome, reason)
    save = asyncio.create_task(save_counts())
    _saves.add(save)
    save.add_done_callback(_saves.discard)


async def save_counts() -> None:
    """Store the counts. Never raises: a count is not worth failing a sign-in."""
    from ..services.auth_service import AuthenticationService

    try:
        await (await AuthenticationService.get_instance()).save_attempt_counts(COUNTS)
    except Exception as exc:  # noqa: BLE001 (kept in memory until the next attempt)
        logger.error("Could not save the sign-up and sign-in counts: %s", exc)


async def finish_saving() -> None:
    """Before the process ends: what is only in memory would be lost."""
    await asyncio.gather(*_saves)
    await save_counts()


def record_attempt(request: Request, status_code: int) -> None:
    """Write the line, and count it, when the request was an attempt."""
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
    if action in _COUNTED:
        count(action, outcome, reason)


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

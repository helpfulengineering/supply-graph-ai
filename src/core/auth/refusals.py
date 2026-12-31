"""Why a sign-up, sign-in, recovery or password change was refused.

Each refusal carries a fixed reason beside its message, so the web app and the
log never depend on wording. A reason is part of the API: add one, never rename
one.
"""

from __future__ import annotations

from enum import Enum

from fastapi import HTTPException
from pydantic import BaseModel


class RefusalReason(str, Enum):
    # Signing up
    USERNAME_TAKEN = "username_taken"
    USERNAME_INVALID = "username_invalid"
    PASSWORD_TOO_SHORT = "password_too_short"
    PASSWORD_TOO_LONG = "password_too_long"
    PASSWORD_IS_A_NAME = "password_is_a_name"
    PASSWORD_COMMON = "password_common"
    REGISTRATION_CLOSED = "registration_closed"
    INVITE_REQUIRED = "invite_required"
    INVITE_UNKNOWN = "invite_unknown"
    INVITE_REVOKED = "invite_revoked"
    INVITE_EXPIRED = "invite_expired"
    INVITE_USED_UP = "invite_used_up"
    # Signing in (never says whether the username exists), or the current
    # password when changing it
    WRONG_CREDENTIALS = "wrong_credentials"
    # Recovering
    RECOVERY_CODE_UNKNOWN = "recovery_code_unknown"
    RECOVERY_OFF = "recovery_off"
    # Opening or using a setup or reset link
    SETUP_LINK_UNKNOWN = "setup_link_unknown"
    SETUP_LINK_EXPIRED = "setup_link_expired"
    SETUP_LINK_USED = "setup_link_used"
    SETUP_LINK_REVOKED = "setup_link_revoked"
    # Changing a password on an account that has none
    NO_PASSWORD = "no_password"
    # Admin work: the password has to be entered (again), or replaced by one
    # that is good enough for an admin
    ADMIN_PASSWORD_NEEDED = "admin_password_needed"
    ADMIN_PASSWORD_WEAK = "admin_password_weak"
    # Any of them
    ACCOUNT_DISABLED = "account_disabled"
    HTTPS_REQUIRED = "https_required"
    ORIGIN_NOT_ALLOWED = "origin_not_allowed"
    RATE_LIMITED = "rate_limited"
    INVALID_REQUEST = "invalid_request"
    SERVER_FAULT = "server_fault"


class RefusalBody(BaseModel):
    """What a refused sign-up, sign-in, recovery or password change answers with."""

    detail: str
    reason: RefusalReason


class Refusal(HTTPException):
    """An HTTP error that also says why, in a word a program can read."""

    def __init__(self, status_code: int, reason: RefusalReason, detail: str) -> None:
        super().__init__(status_code, detail)
        self.reason = reason

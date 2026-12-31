"""Password hashing for member sign-in (#570).

Argon2id at the OWASP minimum: 19 MiB, 2 iterations, parallelism 1. The
parameters live in the hash, so raising them later rehashes a password the
next time it is presented correctly.
"""

from __future__ import annotations

from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .refusals import RefusalReason

_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19 * 1024,
    parallelism=1,
    type=Type.ID,
)

# Verified when the username is unknown, so that path costs an Argon2 check
# too. Computed once: the first login of a missing account must not be the
# only one that pays for building the dummy.
DUMMY_PASSWORD_HASH = _HASHER.hash("ohm-login-dummy")

MIN_PASSWORD_LENGTH = 10
MIN_ADMIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 256

# Case-folded, one to a line. Where it came from is in the .LICENSE.txt beside it.
COMMON_PASSWORDS = Path(__file__).with_name("common_passwords.txt")


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _HASHER.verify(hashed, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_needs_rehash(hashed: str) -> bool:
    return _HASHER.check_needs_rehash(hashed)


def password_problem(
    password: str, username: str, display_name: str, *, admin: bool = False
) -> tuple[RefusalReason, str] | None:
    """Why this password is refused, and how to say so, or None when it is acceptable.

    Length, and whether it is easy to guess: a common password, or a name that
    is already public. Composition rules are not used, because they push people
    onto patterns that are easier to guess. An admin's must be longer.

    Only for a password being set. One that is already in use is never checked.
    """
    shortest = MIN_ADMIN_PASSWORD_LENGTH if admin else MIN_PASSWORD_LENGTH
    if not shortest <= len(password) <= MAX_PASSWORD_LENGTH:
        return (
            RefusalReason.PASSWORD_TOO_SHORT
            if len(password) < shortest
            else RefusalReason.PASSWORD_TOO_LONG
        ), (
            f"{'An admin' if admin else 'A'} password is between {shortest} and "
            f"{MAX_PASSWORD_LENGTH} characters."
        )
    folded = password.casefold()
    if folded == username.casefold() or folded == display_name.strip().casefold():
        return (
            RefusalReason.PASSWORD_IS_A_NAME,
            "Choose a password that is not your username or display name.",
        )
    # Read each time: it takes about a millisecond, and few requests set a password.
    if f"\n{folded}\n".encode() in b"\n" + COMMON_PASSWORDS.read_bytes():
        return (
            RefusalReason.PASSWORD_COMMON,
            "Many people use that password, so it is one of the first that would "
            "be guessed. Choose another.",
        )
    return None

"""The sign-up form states the node's own username and password rules.

The form checks them before sending, so a copy lives in the web app. When the
two differ, people are told a rule the node does not apply, or are refused by
one they were never shown.
"""

import re
from pathlib import Path

from src.core.auth import passwords, usernames

_RULES = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "src"
    / "features"
    / "auth"
    / "accountRules.ts"
).read_text(encoding="utf-8")


def _constant(name: str) -> str:
    match = re.search(rf"const {name} = (.+);", _RULES)
    assert match, f"{name} is not in accountRules.ts"
    return match.group(1)


def test_the_form_and_the_node_agree_on_usernames():
    pattern = usernames._USERNAME.pattern
    assert _constant("USERNAME_PATTERN") == f"/{pattern}/"
    low, high = re.search(r"\{(\d+),(\d+)\}", pattern).groups()
    assert f"{low} to {high} characters" in _RULES
    assert f"{low} to {high} letters" in _RULES


def test_the_form_and_the_node_agree_on_password_length():
    assert int(_constant("MIN_PASSWORD_LENGTH")) == passwords.MIN_PASSWORD_LENGTH
    assert int(_constant("MAX_PASSWORD_LENGTH")) == passwords.MAX_PASSWORD_LENGTH
    assert (
        int(_constant("MIN_ADMIN_PASSWORD_LENGTH"))
        == passwords.MIN_ADMIN_PASSWORD_LENGTH
    )

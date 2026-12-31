"""Every sign-up, sign-in, recovery and password change says why it failed.

Each reason is produced through the real API and looked for in two places: the
response, and the text the log formatter writes. The second is not the same as
checking the logging call. The formatter used to drop most of what was attached
to a line, and nothing noticed.
"""

import io
import json
import logging
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from src.config import settings
from src.core.api.account_attempts import COUNTS
from src.core.auth import admin_role, invites
from src.core.auth.login_limit import clear_login_attempts, note_login_failure
from src.core.auth.refusals import RefusalReason
from src.core.services.auth_service import AuthenticationService
from src.core.utils.logging import StructuredLogFormatter

pytestmark = pytest.mark.integration

PASSWORD = "a rather secret phrase"
NEW_PASSWORD = "a newer secret phrase"
# Long enough for a member, and not for an admin
SHORT = "correct horse"
NAME = "Zebedee Quux"


@pytest.fixture
def log():
    """Everything logged during a test, exactly as an operator would read it."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(StructuredLogFormatter())
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield stream
    root.removeHandler(handler)
    root.setLevel(level)


def _attempts(log):
    lines = [json.loads(line) for line in log.getvalue().splitlines()]
    return [line for line in lines if "outcome" in line]


class Node:
    """The three forms, sent the way the web app sends them."""

    def __init__(self, client, monkeypatch):
        self.client, self.monkeypatch = client, monkeypatch
        self.username = f"zeb-{uuid4().hex[:12]}"

    def _post(self, form, body, **headers):
        self.client.cookies.clear()
        return self.client.post(f"/api/identity/{form}", json=body, headers=headers)

    def sign_up(self, headers={}, **changes):
        body = {
            "username": self.username,
            "password": PASSWORD,
            "display_name": NAME,
            **changes,
        }
        return self._post("register", body, **headers)

    def sign_in(self, headers={}, **changes):
        body = {"username": self.username, "password": PASSWORD, **changes}
        return self._post("login", body, **headers)

    def recover(self, code, password=PASSWORD):
        return self._post("recover", {"code": code, "password": password})

    def change_password(self, current=PASSWORD, new=NEW_PASSWORD, **headers):
        """As the page does: with the session, and its token in a header."""
        return self.client.post(
            "/api/identity/password",
            json={"current_password": current, "new_password": new},
            headers={
                "X-OHM-CSRF": self.client.cookies.get("ohm_csrf") or "",
                **headers,
            },
        )

    def call(self, method, *args, **kwargs):
        async def run():
            service = await AuthenticationService.get_instance()
            return await getattr(service, method)(*args, **kwargs)

        return self.client.portal.call(run)

    def shielded(self):
        self.monkeypatch.setattr(settings, "OHM_SECURITY_MODE", "shielded")

    def invited(self, **changes):
        """Sign up with an invite that has ``changes`` made to it."""
        self.call("set_registration", "invite")
        minted = self.call("mint_invite", ttl_days=1)

        async def change():
            service = await AuthenticationService.get_instance()
            manager = service._settings_manager()
            invite = await invites.load(manager, minted.invite_id)
            for name, value in changes.items():
                setattr(invite, name, value)
            await invites.save(manager, invite)

        self.client.portal.call(change)
        return self.sign_up(invite=minted.token)

    def break_storage(self, prefix):
        """Make reads and writes under ``prefix`` fail, as when storage is down."""
        service = self.client.portal.call(AuthenticationService.get_instance)
        manager = service._auth_storage.storage_service.manager
        for name in ("get_object", "put_object"):
            real = getattr(manager, name)

            async def broken(key, *args, _real=real, **kwargs):
                if key.startswith(prefix):
                    raise OSError(f"Failed to reach {key}")
                return await _real(key, *args, **kwargs)

            self.monkeypatch.setattr(manager, name, broken)


@pytest.fixture
def node(client, monkeypatch):
    clear_login_attempts()
    # Set on a node that never had a choice stored, and left as it was found.
    yield Node(client, monkeypatch)
    monkeypatch.undo()
    Node(client, monkeypatch).call("set_registration", "open")
    clear_login_attempts()
    client.cookies.clear()


def _taken(node):
    node.sign_up()
    return node.sign_up()


def _closed(node):
    node.call("set_registration", "closed")
    return node.sign_up()


def _no_invite(node):
    node.call("set_registration", "invite")
    return node.sign_up()


def _unknown_invite(node):
    node.call("set_registration", "invite")
    return node.sign_up(invite="not-one")


def _disabled(node):
    account_id = node.sign_up().json()["account_id"]
    node.call("disable_account", account_id)
    return node.sign_in()


def _disabled_recovery(node):
    made = node.sign_up().json()
    node.call("disable_account", made["account_id"])
    return node.recover(made["recovery_code"])


def _slowed(node):
    for _ in range(5):
        note_login_failure(node.username)
    return node.sign_in()


def _http_on_shielded(node):
    node.shielded()
    return node.sign_in()


def _shielded_recovery(node):
    node.shielded()
    # Without a password, as `ohm identity recover` sends it.
    return node._post("recover", {"code": "anything"})


def _storage_down(node):
    node.sign_up()
    node.break_storage("auth/usernames")
    return node.sign_in()


def _change(node, *args):
    node.sign_up()
    return node.change_password(*args)


def _slowed_change(node):
    node.sign_up()
    for _ in range(5):
        note_login_failure(node.username)
    return node.change_password()


def _change_without_one(node):
    made = node._post("register", {"display_name": NAME}).json()
    return node.change_password(Authorization=f"Bearer {made['key']['token']}")


def _unlock(node, password=PASSWORD, chosen=PASSWORD):
    account_id = node.sign_up(password=chosen).json()["account_id"]

    async def grant():
        service = await AuthenticationService.get_instance()
        manager = service._settings_manager()
        await admin_role.grant(manager, account_id, account_id)

    node.client.portal.call(grant)
    return node.client.post(
        "/api/identity/admin/unlock",
        json={"password": password},
        headers={"X-OHM-CSRF": node.client.cookies.get("ohm_csrf")},
    )


R = RefusalReason
CASES = [
    ("sign_up", R.USERNAME_TAKEN, 409, _taken),
    ("sign_up", R.USERNAME_INVALID, 422, lambda n: n.sign_up(username="a b")),
    ("sign_up", R.PASSWORD_TOO_SHORT, 422, lambda n: n.sign_up(password="short")),
    ("sign_up", R.PASSWORD_IS_A_NAME, 422, lambda n: n.sign_up(password=NAME)),
    ("sign_up", R.PASSWORD_COMMON, 422, lambda n: n.sign_up(password="Password123")),
    ("sign_up", R.REGISTRATION_CLOSED, 403, _closed),
    ("sign_up", R.INVITE_REQUIRED, 403, _no_invite),
    ("sign_up", R.INVITE_UNKNOWN, 403, _unknown_invite),
    ("sign_up", R.INVITE_REVOKED, 403, lambda n: n.invited(revoked=True)),
    (
        "sign_up",
        R.INVITE_EXPIRED,
        403,
        lambda n: n.invited(expires_at=datetime.utcnow() - timedelta(days=1)),
    ),
    ("sign_up", R.INVITE_USED_UP, 403, lambda n: n.invited(use_limit=1, uses=1)),
    ("sign_up", R.INVALID_REQUEST, 422, lambda n: n.sign_up(password=None)),
    ("sign_up", R.PASSWORD_TOO_LONG, 422, lambda n: n.sign_up(password="x" * 257)),
    ("sign_in", R.WRONG_CREDENTIALS, 401, lambda n: n.sign_in()),
    ("sign_in", R.INVALID_REQUEST, 422, lambda n: n.sign_in(password="")),
    ("sign_in", R.ACCOUNT_DISABLED, 403, _disabled),
    ("sign_in", R.RATE_LIMITED, 429, _slowed),
    ("sign_in", R.HTTPS_REQUIRED, 403, _http_on_shielded),
    (
        "sign_in",
        R.ORIGIN_NOT_ALLOWED,
        403,
        lambda n: n.sign_in(headers={"Origin": "https://evil.example"}),
    ),
    ("sign_in", R.SERVER_FAULT, 500, _storage_down),
    ("recovery", R.RECOVERY_CODE_UNKNOWN, 401, lambda n: n.recover("not-one")),
    ("recovery", R.RECOVERY_OFF, 403, _shielded_recovery),
    ("recovery", R.ACCOUNT_DISABLED, 403, _disabled_recovery),
    (
        "recovery",
        R.PASSWORD_COMMON,
        422,
        lambda n: n.recover(n.sign_up().json()["recovery_code"], "password123"),
    ),
    # Not a 401: the web app reads that as the session having ended.
    ("password_change", R.WRONG_CREDENTIALS, 403, lambda n: _change(n, "not it")),
    ("password_change", R.RATE_LIMITED, 429, _slowed_change),
    (
        "password_change",
        R.PASSWORD_COMMON,
        422,
        lambda n: _change(n, PASSWORD, "password123"),
    ),
    ("password_change", R.NO_PASSWORD, 409, _change_without_one),
    ("admin_unlock", R.WRONG_CREDENTIALS, 403, lambda n: _unlock(n, "not it")),
    ("admin_unlock", R.ADMIN_PASSWORD_WEAK, 422, lambda n: _unlock(n, SHORT, SHORT)),
]


@pytest.mark.parametrize(
    "action, reason, status, attempt",
    CASES,
    ids=[f"{action}-{reason.value}" for action, reason, _, _ in CASES],
)
def test_the_reason_is_in_the_response_and_in_the_log(
    node, log, action, reason, status, attempt
):
    response = attempt(node)

    assert response.status_code == status, response.text
    assert response.json()["reason"] == reason.value

    line = _attempts(log)[-1]
    assert (line["action"], line["reason"]) == (action, reason.value)
    assert line["status_code"] == status
    assert line["request_id"] == response.headers["x-request-id"]
    fault = reason is R.SERVER_FAULT
    assert line["outcome"] == ("failed" if fault else "refused")
    assert line["level"] == ("ERROR" if fault else "INFO")


def test_every_reason_is_covered_above():
    # Any admin request can be refused for the first: see test_admin_role.py. The
    # others are in test_setup_links.py.
    elsewhere = {
        R.ADMIN_PASSWORD_NEEDED,
        R.SETUP_LINK_UNKNOWN,
        R.SETUP_LINK_EXPIRED,
        R.SETUP_LINK_USED,
        R.SETUP_LINK_REVOKED,
    }
    assert {reason for _, reason, _, _ in CASES} | elsewhere == set(RefusalReason)


def test_an_attempt_that_works_is_one_line_too(node, log):
    code = node.sign_up().json()["recovery_code"]
    node.sign_in()
    node.recover(code)

    assert [(a["action"], a["outcome"], a.get("reason")) for a in _attempts(log)] == [
        ("sign_up", "succeeded", None),
        ("sign_in", "succeeded", None),
        ("recovery", "succeeded", None),
    ]


def test_a_changed_password_is_logged_but_not_counted(node, log):
    """The daily numbers have three columns, and an older node reads them too."""
    node.sign_up()
    before = node.call("signup_stats", COUNTS)
    assert node.change_password().status_code == 200
    line = _attempts(log)[-1]
    assert (line["action"], line["outcome"]) == ("password_change", "succeeded")
    assert node.call("signup_stats", COUNTS) == before


def test_an_unknown_username_and_a_wrong_password_look_the_same(node):
    unknown = node.sign_in()
    node.sign_up()
    wrong = node.sign_in(password="not that one")
    assert unknown.json() == wrong.json()


def test_nothing_a_person_typed_is_ever_logged(node, log):
    """At debug level, with every kind of outcome, including storage failing."""
    made = node.sign_up().json()
    node.sign_up()
    node.sign_up(password="another secret phrase" * 20)
    node.sign_in()
    node.sign_in(password="another secret phrase")
    invite = node.call("mint_invite", ttl_days=1).token
    node.sign_up(username=f"{node.username}-2", invite=invite)
    recovered = node.recover(made["recovery_code"]).json()
    node.change_password("another secret phrase")
    node.change_password()
    node.change_password(NEW_PASSWORD, PASSWORD)
    for prefix in ("auth/usernames", "auth/accounts"):
        node.break_storage(prefix)
        assert node.sign_in().status_code == 500
        assert node.sign_up(username=f"{node.username}-3").status_code == 500

    text = log.getvalue()
    assert "auth/usernames/[username]" in text, "the storage failure was not logged"
    for private in (
        node.username,
        NAME,
        PASSWORD,
        NEW_PASSWORD,
        "another secret phrase",
        invite,
        made["recovery_code"],
        recovered["recovery_code"],
    ):
        assert private not in text


def _stored(node):
    async def keys():
        service = await AuthenticationService.get_instance()
        manager = service._settings_manager()
        return {
            obj["key"]
            for prefix in ("auth/", "identity/")
            async for obj in manager.list_objects(prefix=prefix)
        }

    return node.client.portal.call(keys)


def test_a_taken_username_leaves_nothing_behind(node):
    node.sign_up()
    before = _stored(node)
    assert node.sign_up().status_code == 409
    assert _stored(node) == before


@pytest.mark.parametrize(
    "broken, password",
    [
        ("auth/usernames", PASSWORD),
        ("auth/recovery-index", PASSWORD),
        ("auth/api-keys", PASSWORD),
        ("auth/api-key-index", PASSWORD),
        ("auth/recovery-index", None),
        ("auth/api-keys", None),
        ("auth/api-key-index", None),
    ],
)
def test_a_sign_up_that_fails_part_way_leaves_nothing_behind(
    client, monkeypatch, node, broken, password
):
    # Without a password, as `ohm identity register` sends it.
    username = node.username if password else None
    before = _stored(node)
    with monkeypatch.context() as patch:
        Node(client, patch).break_storage(broken)
        failed = node.sign_up(username=username, password=password)
    assert failed.status_code == 500
    assert failed.json()["reason"] == "server_fault"
    assert _stored(node) == before

    # So the same person can try again, under the same name.
    assert node.sign_up(username=username, password=password).status_code == 201


def test_unused_accounts_are_listed_and_the_rest_are_not(node):
    from src.core.models.account import AccountCreate

    member = node.sign_up().json()["account_id"]
    leftover = str(node.call("create_account", AccountCreate(display_name="Left")).id)
    listed = {a.id.hex for a in node.call("list_unused_accounts")}
    assert leftover.replace("-", "") in listed
    assert member.replace("-", "") not in listed

    node.client.cookies.clear()
    everyone = node.client.get("/api/identity/accounts").json()
    unused = node.client.get("/api/identity/accounts?unused=true").json()
    assert {leftover, member} <= {a["id"] for a in everyone}
    assert leftover in {a["id"] for a in unused}
    assert member not in {a["id"] for a in unused}

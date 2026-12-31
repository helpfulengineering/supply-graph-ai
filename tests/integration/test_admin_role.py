"""An admin is an account with a role, and uses it by entering their password.

The role alone gives nothing: a locked admin's session can do what a member's can.
"""

import io
import json
import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from src.config import settings
from src.core.auth import admin_role
from src.core.auth.login_limit import clear_login_attempts
from src.core.federation.identity import generate_identity, sign_payload
from src.core.main import api_v1
from src.core.models.account import AccountCreate, AccountKind
from src.core.models.auth import APIKeyCreate
from src.core.models.capability import CapabilityGrant, Scope
from src.core.services.auth_service import AuthenticationService
from src.core.storage.constants import (
    AUTH_ADMIN_ACTIVITY_PREFIX,
    AUTH_ADMIN_UNLOCKS_PREFIX,
    AUTH_ADMINS_PREFIX,
)
from src.core.utils.logging import StructuredLogFormatter

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
SHORT = "correct horse"  # long enough for a member, not for an admin
ME = "/api/identity/whoami"


class Browser:
    """One signed-in browser. Each keeps its own cookies."""

    def __init__(self, client, account_id, username, password):
        self.client, self.id, self.username = client, account_id, username
        self.sign_in(password)

    def sign_in(self, password):
        self.client.cookies.clear()
        answer = self.client.post(
            "/api/identity/login",
            json={"username": self.username, "password": password},
        )
        assert answer.status_code == 200, answer.text
        self.cookies = dict(self.client.cookies)
        self.signed_in_as = answer.json()
        self.client.cookies.clear()

    def send(self, method, path, **kwargs):
        cookies = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        return self.client.request(
            method,
            path,
            headers={"Cookie": cookies, "X-OHM-CSRF": self.cookies["ohm_csrf"]},
            **kwargs,
        )

    def unlock(self, password=PASSWORD, **more):
        return self.send(
            "POST", "/api/identity/admin/unlock", json={"password": password, **more}
        )

    def me(self):
        return self.send("GET", ME).json()

    @property
    def unlocked(self):
        return "admin" in self.me()["permissions"]


class Node:
    def __init__(self, client):
        self.client = client
        self.key = {"Authorization": f"Bearer {self.make_key('admin').token}"}

    def run(self, work):
        async def run():
            return await work(await AuthenticationService.get_instance())

        return self.client.portal.call(run)

    def make_key(self, *permissions, account_id=None):
        data = APIKeyCreate(
            name="k", permissions=list(permissions), account_id=account_id
        )
        return self.run(lambda service: service.create_api_key(data))

    def member(self, password=PASSWORD):
        username = f"m-{uuid4().hex[:12]}"
        made = self.client.post(
            "/api/identity/register",
            json={
                "display_name": "Ada",
                "username": username,
                "password": password,
            },
        )
        assert made.status_code == 201, made.text
        browser = Browser(self.client, made.json()["account_id"], username, password)
        browser.recovery_code = made.json()["recovery_code"]
        return browser

    def change(self, method, account_id):
        return self.client.request(
            method, f"/api/identity/accounts/{account_id}/admin", headers=self.key
        )

    def admin(self, password=PASSWORD, unlock=False):
        browser = self.member(password)
        assert self.change("PUT", browser.id).status_code == 200
        if unlock:
            assert browser.unlock(password).status_code == 204
        return browser

    def rewind(self, browser, prefix, ago):
        """Make one of the session's times ``ago`` in the past."""
        session = UUID(browser.me()["key_id"])

        async def write(service):
            manager, now = service._settings_manager(), datetime.utcnow()
            await admin_role._write(manager, prefix, session, now - ago)
            # Or the unlock would be from before they were an admin
            await admin_role._write(
                manager, AUTH_ADMINS_PREFIX, UUID(browser.id), now - timedelta(days=1)
            )

        self.run(write)

    def old_grant(self, browser, permissions, floor=("read",), **changes):
        """Store a grant as 0.19 did. Issuing one with ``admin`` is refused now."""
        subject = browser.me()["subject_did"]

        async def write(service):
            signer = service._node_signing
            grant = CapabilityGrant(
                **{
                    "issuer_did": signer.did,
                    "subject_did": subject,
                    "permissions": permissions,
                    "coarse_floor": list(floor),
                    "scope": service.local_node_scope(),
                    "expires_at": datetime.utcnow() + timedelta(days=30),
                    **changes,
                }
            )
            grant.signature = sign_payload(signer.private_key, grant.signing_payload())
            await service._grant_store.save_grant(grant)
            return grant

        return self.run(write)


async def _forget_admins(service):
    """Other tests on the shared node count the admins it has."""
    manager = service._settings_manager()
    for account_id in await admin_role.list_admins(manager):
        await admin_role.remove(manager, account_id, account_id)
    for key in await service.list_api_keys():
        if "admin" in key.permissions and not key.revoked:
            await service.revoke_api_key(key.key_id)


@pytest.fixture
def node(client, monkeypatch):
    monkeypatch.setattr("src.config.settings.ENVIRONMENT", "production")
    clear_login_attempts()
    client.cookies.clear()
    node = Node(client)
    node.run(lambda service: service.set_registration("open"))
    monkeypatch.setattr(
        AuthenticationService._instance, "_node_signing", generate_identity("node")
    )
    yield node
    node.run(_forget_admins)
    client.cookies.clear()
    clear_login_attempts()


@pytest.fixture
def log():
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


# --- Every admin route -------------------------------------------------------


def _needs_admin(dependant):
    """Whether the route asks for admin (or coordinate, which admin includes)."""
    for sub in dependant.dependencies:
        name = getattr(sub.call, "__qualname__", "")
        if name in {
            "require_admin_strict",
            "require_recent_admin",
            "require_coordinate",
        }:
            return True
        if name == "require_permission.<locals>.dependency":
            if sub.call.__closure__[0].cell_contents == "admin":
                return True
        if _needs_admin(sub):
            return True
    return False


ADMIN_ROUTES = [
    route
    for route in api_v1.routes
    if isinstance(route, APIRoute) and _needs_admin(route.dependant)
]
REACHED = 418


def _expired_unlock(node):
    browser = node.admin(unlock=True)
    node.rewind(browser, AUTH_ADMIN_UNLOCKS_PREFIX, admin_role.UNLOCK_LIMIT)
    return browser


def _removed(node):
    browser = node.admin(unlock=True)
    assert node.change("DELETE", browser.id).status_code == 200
    return browser


def _granted(node):
    """A member who was an admin on 0.19, through a grant."""
    member = node.member()
    node.old_grant(member, ["admin"])
    return member


NEEDED = "admin_password_needed"


@pytest.mark.parametrize(
    "caller, reason",
    [
        (Node.member, None),
        (Node.admin, NEEDED),
        (lambda node: node.admin(unlock=True), REACHED),
        (_expired_unlock, NEEDED),
        (_removed, None),
        (_granted, None),
    ],
    ids=["member", "locked", "unlocked", "expired", "removed", "granted"],
)
def test_only_an_unlocked_admin_reaches_an_admin_route(
    node, monkeypatch, caller, reason
):
    assert len(ADMIN_ROUTES) > 30, "the walk no longer finds the admin routes"

    async def reached(**_):
        raise HTTPException(REACHED)

    # Before the handlers are replaced: some of these are admin routes themselves.
    browser = caller(node)
    monkeypatch.setattr(settings, "OHM_FEDERATION_ENABLED", True)
    for route in ADMIN_ROUTES:
        monkeypatch.setattr(route.dependant, "call", reached)

    wrong = {}
    for route in ADMIN_ROUTES:
        path = route.path
        for name in route.param_convertors:
            path = path.replace(f"{{{name}}}", str(uuid4()))
            path = path.replace(f"{{{name}:path}}", str(uuid4()))
        for method in route.methods:
            answer = browser.send(method, path)
            if reason == REACHED:
                # 422: the body is read after the caller has been let in.
                ok = answer.status_code in (REACHED, 422)
            else:
                ok = (answer.status_code, answer.json().get("reason")) == (403, reason)
            if not ok:
                wrong[f"{method} {path}"] = (answer.status_code, answer.text[:120])
    assert wrong == {}


# --- Locking -----------------------------------------------------------------


def test_whoami_says_whether_they_are_an_admin_and_unlocked(node):
    member = node.member().me()
    assert (member["admin_role"], member["permissions"]) == (False, ["read", "write"])

    admin = node.admin()
    admin.sign_in(PASSWORD)
    for locked in (admin.signed_in_as, admin.me()):
        assert (locked["admin_role"], locked["permissions"]) == (
            True,
            ["read", "write"],
        )
    admin.unlock()
    assert admin.me()["permissions"] == ["read", "write", "admin"]
    assert not {"unlocked_at", "is_session"} & set(admin.me())


def test_it_locks_after_half_an_hour_without_an_admin_request(node):
    admin = node.admin(unlock=True)
    ago = admin_role.IDLE_LIMIT
    node.rewind(admin, AUTH_ADMIN_UNLOCKS_PREFIX, ago)
    assert not admin.unlocked

    node.rewind(admin, AUTH_ADMIN_ACTIVITY_PREFIX, ago - timedelta(minutes=2))
    assert admin.unlocked
    # Being signed in is not admin work. An admin request is, and starts it over.
    node.rewind(admin, AUTH_ADMIN_ACTIVITY_PREFIX, ago - timedelta(minutes=1))
    assert admin.send("GET", "/api/identity/accounts").status_code == 200

    session = UUID(admin.me()["key_id"])

    async def last_use(service):
        return await admin_role._read(
            service._settings_manager(), AUTH_ADMIN_ACTIVITY_PREFIX, session
        )

    assert datetime.utcnow() - node.run(last_use) < timedelta(minutes=1)


def test_four_hours_is_the_most_however_busy_they_are(node):
    admin = node.admin(unlock=True)
    admin.send("GET", "/api/identity/accounts")
    node.rewind(admin, AUTH_ADMIN_UNLOCKS_PREFIX, admin_role.UNLOCK_LIMIT)
    assert not admin.unlocked


def test_locking_and_signing_out_end_it(node):
    admin = node.admin(unlock=True)
    assert admin.send("POST", "/api/identity/admin/lock").status_code == 204
    assert not admin.unlocked

    admin.unlock()
    admin.send("POST", "/api/identity/logout")
    assert admin.send("GET", ME).status_code == 401
    admin.sign_in(PASSWORD)
    assert not admin.unlocked


def test_unlocking_is_for_one_browser(node):
    admin = node.admin(unlock=True)
    other = Browser(node.client, admin.id, admin.username, PASSWORD)
    assert admin.unlocked and not other.unlocked


def test_a_lock_is_not_undone_by_a_request_in_progress(node):
    admin = node.admin(unlock=True)
    session = UUID(admin.me()["key_id"])
    admin.send("POST", "/api/identity/admin/lock")
    node.run(
        lambda service: admin_role.record_use(service._settings_manager(), session)
    )
    assert not admin.unlocked


def test_getting_the_role_back_does_not_unlock(node):
    admin = node.admin(unlock=True)
    node.change("DELETE", admin.id)
    node.change("PUT", admin.id)
    assert admin.me()["admin_role"] and not admin.unlocked


def test_making_an_admin_an_admin_again_does_not_lock_them(node):
    admin = node.admin(unlock=True)
    assert node.change("PUT", admin.id).status_code == 200
    assert admin.unlocked


# --- Entering the password ---------------------------------------------------


def test_a_wrong_password_is_a_403_and_slows_them_down(node):
    admin = node.admin()
    answers = [admin.unlock("not it at all really").status_code for _ in range(5)]
    assert answers == [403] * 5
    assert admin.unlock().json()["reason"] == "rate_limited"
    assert admin.send("GET", ME).status_code == 200
    assert not admin.unlocked


def test_a_password_too_weak_for_an_admin_is_replaced_there_and_then(node):
    admin = node.admin(SHORT)
    other = Browser(node.client, admin.id, admin.username, SHORT)

    weak = admin.unlock(SHORT)
    assert (weak.status_code, weak.json()["reason"]) == (422, "admin_password_weak")
    still = admin.unlock(SHORT, new_password="shorter one")
    assert still.json()["reason"] == "password_too_short"
    assert not admin.unlocked

    assert admin.unlock(SHORT, new_password=PASSWORD).status_code == 204
    assert admin.unlocked
    assert other.send("GET", ME).status_code == 401
    admin.sign_in(PASSWORD)


def test_an_admin_who_changes_or_recovers_a_password_needs_a_long_one(node):
    admin = node.admin()
    changed = admin.send(
        "POST",
        "/api/identity/password",
        json={"current_password": PASSWORD, "new_password": SHORT},
    )
    assert changed.json()["reason"] == "password_too_short"

    def recover(password):
        node.client.cookies.clear()
        return node.client.post(
            "/api/identity/recover",
            json={"code": admin.recovery_code, "password": password},
        )

    assert recover(SHORT).json()["reason"] == "password_too_short"
    assert recover(PASSWORD).status_code == 200
    admin.sign_in(PASSWORD)
    assert admin.me()["admin_role"] and not admin.unlocked


def test_a_member_and_a_key_have_nothing_to_unlock(node):
    assert node.member().unlock().status_code == 403
    node.client.cookies.clear()
    refused = node.client.post(
        "/api/identity/admin/unlock", json={"password": PASSWORD}, headers=node.key
    )
    assert refused.status_code == 409


# --- Giving and taking away the role -----------------------------------------


def test_changing_who_is_an_admin_needs_a_recent_password(node):
    admin, member = node.admin(unlock=True), node.member()
    path = f"/api/identity/accounts/{member.id}/admin"
    assert admin.send("PUT", path).status_code == 200
    assert member.me()["admin_role"]

    node.rewind(admin, AUTH_ADMIN_UNLOCKS_PREFIX, admin_role.RECENT_PASSWORD)
    assert admin.unlocked
    refused = admin.send("DELETE", path)
    assert (refused.status_code, refused.json()["reason"]) == (403, NEEDED)
    assert admin.unlock().status_code == 204
    assert admin.send("DELETE", path).status_code == 200
    assert not member.me()["admin_role"]


def test_only_a_person_with_a_password_can_be_an_admin(node):
    async def create(service):
        made = [
            await service.create_account(AccountCreate(display_name="x", kind=kind))
            for kind in (AccountKind.PERSON, AccountKind.SPACE)
        ]
        return [account.id for account in made]

    for account_id in node.run(create):
        assert node.change("PUT", account_id).status_code == 409
    disabled = node.member()
    node.run(lambda service: service.disable_account(UUID(disabled.id)))
    assert node.change("PUT", disabled.id).status_code == 409
    assert node.change("PUT", uuid4()).status_code == 404


def test_removing_the_role_revokes_admin_keys_and_no_others(node):
    admin = node.admin()
    admin_key = node.make_key("read", "admin", account_id=UUID(admin.id))
    own_key = node.make_key("read", "write", account_id=UUID(admin.id))
    node.change("DELETE", admin.id)

    def status(key):
        return node.client.get(
            ME, headers={"Authorization": f"Bearer {key.token}"}
        ).status_code

    assert (status(admin_key), status(own_key)) == (401, 200)
    assert admin.send("GET", ME).status_code == 200


def test_accounts_say_who_is_an_admin(node):
    admin, member = node.admin(), node.member()
    node.client.cookies.clear()
    rows = node.client.get("/api/identity/accounts", headers=node.key).json()
    admins = {row["id"]: row["admin"] for row in rows}
    assert (admins[admin.id], admins[member.id]) == (True, False)


@pytest.fixture
def only_these_admins(node, monkeypatch):
    """Ignore admins that other tests left behind on the shared node."""
    monkeypatch.setattr(settings, "API_KEYS", ["operator"])
    node.key = {"Authorization": "Bearer operator"}

    node.run(_forget_admins)


def test_the_last_admin_stays_one(node, only_these_admins, monkeypatch):
    first = node.admin(unlock=True)
    # The master key counts, until this node stops accepting it.
    monkeypatch.setattr(settings, "AUTH_MODE", "storage")

    def refused(method, path):
        answer = first.send(method, f"/api/identity/accounts/{first.id}/{path}")
        return answer.status_code == 409 and "only account" in answer.json()["detail"]

    assert refused("DELETE", "admin")
    assert refused("POST", "disable")

    monkeypatch.setattr(settings, "AUTH_MODE", "hybrid")
    second = node.admin()
    monkeypatch.setattr(settings, "AUTH_MODE", "storage")
    assert not refused("DELETE", "admin")
    assert not first.me()["admin_role"] and second.me()["admin_role"]


# --- Checks that are not a dependency ----------------------------------------


def test_an_admin_key_is_never_made_from_a_browser(node):
    admin = node.admin()
    body = {"name": "k", "permissions": ["read", "admin"]}
    assert admin.send("POST", "/api/identity/keys", json=body).status_code == 403
    admin.unlock()
    assert admin.send("POST", "/api/identity/keys", json=body).status_code == 403


def test_a_key_made_in_a_browser_is_their_own(node):
    admin = node.admin(unlock=True)
    made = admin.send(
        "POST", "/api/identity/keys", json={"name": "k", "permissions": ["read"]}
    ).json()
    me = node.client.get(ME, headers={"Authorization": f"Bearer {made['token']}"})
    assert me.json()["account_id"] == admin.id
    assert made["expires_at"]

    def listed(query=""):
        rows = admin.send("GET", f"/api/identity/keys{query}").json()
        return {row["key_id"] for row in rows}

    assert listed("?mine=true") == {made["key_id"]}
    assert listed() > listed("?mine=true")


def test_someone_elses_key_needs_the_password_and_not_a_404(node):
    admin, member = node.admin(), node.member()
    key = node.make_key("read", account_id=UUID(member.id))
    path = f"/api/identity/keys/{key.key_id}"
    for_member = {"name": "k", "permissions": ["read"], "account_id": member.id}

    def answers(browser):
        return [
            browser.send(*request)
            for request in (("POST", f"{path}/renew"), ("DELETE", path))
        ] + [browser.send("POST", "/api/identity/keys", json=for_member)]

    assert [a.json().get("reason") for a in answers(admin)] == [NEEDED] * 3
    assert [a.status_code for a in answers(node.member())] == [404, 404, 201]
    admin.unlock()
    assert [a.status_code for a in answers(admin)] == [200, 200, 201]


# --- Admin grants from before the role ----------------------------------------


@pytest.mark.parametrize(
    "permissions, floor, left",
    [
        (["admin"], ["read"], ["read"]),
        (["write"], ["admin"], ["write"]),
        (["admin", "coordinate"], ["read", "admin"], ["coordinate", "read"]),
    ],
)
def test_an_old_admin_grant_gives_everything_but_admin(node, permissions, floor, left):
    member = node.member()
    node.old_grant(member, permissions, floor)
    assert member.me()["capabilities"] == left

    key = node.make_key("read", account_id=UUID(member.id))
    by_key = {"Authorization": f"Bearer {key.token}"}
    members = 200 if "coordinate" in left else 403
    for path, expected in (("accounts", 403), ("members", members)):
        path = f"/api/identity/{path}"
        assert member.send("GET", path).status_code == expected
        assert node.client.get(path, headers=by_key).status_code == expected


def test_an_admin_sees_whose_admin_grants_stopped_working(node, log):
    affected = [node.member(), node.member()]
    node.old_grant(affected[0], ["admin"])
    node.old_grant(affected[1], ["read"], floor=["admin"])

    others = [node.member() for _ in range(4)] + [node.admin()]
    node.old_grant(others[0], ["coordinate"])
    node.old_grant(others[1], ["admin"], expires_at=datetime.utcnow())
    node.old_grant(others[2], ["admin"], scope=Scope(kind="space", target="did:x"))
    node.old_grant(others[3], ["admin"], issuer_did=generate_identity("x").did)
    node.old_grant(others[4], ["admin"])

    def listed():
        rows = node.client.get("/api/identity/accounts", headers=node.key).json()
        return {r["id"]: r["lost_admin_did"] for r in rows if r["lost_admin_did"]}

    # With the DID, because revoking a grant takes one
    assert listed() == {b.id: b.me()["subject_did"] for b in affected}
    assert node.run(lambda service: service.warn_of_admin_grants()) == 2
    for browser in affected:
        assert browser.id in log.getvalue()
        assert browser.username not in log.getvalue()

    # Nobody was made an admin by the upgrade. Doing it takes them off the list.
    assert affected[0].me()["admin_role"] is False
    assert node.change("PUT", affected[0].id).status_code == 200
    assert list(listed()) == [affected[1].id]
    node.client.post(
        f"/api/identity/accounts/{affected[1].id}/disable", headers=node.key
    )
    assert listed() == {}


@pytest.mark.parametrize(
    "asked",
    [
        {"permissions": ["admin"]},
        {"permissions": ["read", "admin"], "scope": {"kind": "space", "target": "x"}},
        {"permissions": ["read"], "coarse_floor": ["admin"]},
    ],
)
def test_a_grant_cannot_carry_admin(node, asked):
    did = node.member().me()["subject_did"]
    scope = node.run(_node_scope).model_dump()
    for issuer in (None, did):  # the node, or the member signing their own
        answer = node.client.post(
            "/api/identity/grants",
            headers=node.key,
            json={"subject_did": did, "scope": scope, "issuer_did": issuer, **asked},
        )
        assert answer.status_code == 409
        assert "Make admin" in answer.json()["detail"]
    assert node.run(lambda service: service.list_grants(did)) == []


async def _node_scope(service):
    return service.local_node_scope()


# --- The log -----------------------------------------------------------------


def test_every_change_and_refusal_is_logged_by_account_id_only(node, log):
    admin = node.admin(SHORT)
    admin.unlock("a wrong password here")
    admin.unlock(SHORT)
    admin.unlock(SHORT, new_password=PASSWORD)
    admin.send("POST", "/api/identity/admin/lock")
    admin.send("GET", "/api/identity/accounts")
    node.change("DELETE", admin.id)
    admin.unlock()

    text = log.getvalue()
    said = [json.loads(line).get("message", "") for line in text.splitlines()]
    for expected in (
        f"Account {admin.id} made an admin by",
        f"Unlock refused for account {admin.id}: wrong_credentials",
        f"Unlock refused for account {admin.id}: admin_password_weak",
        f"Unlocked admin access for account {admin.id}",
        f"Locked admin access for account {admin.id}",
        f"Admin access is locked for account {admin.id}",
        f"Account {admin.id} removed as admin by",
        f"Unlock refused: {admin.id} is not an admin",
    ):
        assert any(expected in line for line in said), expected
    for private in (admin.username, SHORT, PASSWORD, "a wrong password here"):
        assert private not in text

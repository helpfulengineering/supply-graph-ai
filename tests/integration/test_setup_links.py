"""One-time links: an admin adds a person, or lets a locked-out member back in."""

import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest

from src.core.auth import admin_role, setup_links
from src.core.models.account import ROOT_ACCOUNT_ID, AccountCreate, AccountKind
from src.core.storage.constants import AUTH_ADMIN_UNLOCKS_PREFIX, AUTH_ACCOUNTS_PREFIX
from tests.integration.test_admin_role import (  # noqa: F401 (fixtures)
    NEEDED,
    PASSWORD,
    Browser,
    log,
    node,
)

pytestmark = pytest.mark.integration

LINKS = "/api/identity/setup-links"
NEW = "a different long phrase"


def create(node, **body):
    return node.client.post(LINKS, headers=node.key, json=body)


def token_for(node, **body):
    answer = create(node, **body)
    assert answer.status_code == 201, answer.text
    return answer.json()["token"]


def check(node, token):
    node.client.cookies.clear()
    return node.client.post(f"{LINKS}/check", json={"token": token})


def use(node, token, **body):
    node.client.cookies.clear()
    return node.client.post(
        f"{LINKS}/use", json={"token": token, "password": NEW, **body}
    )


def name():
    return f"m-{uuid4().hex[:12]}"


def account(node, account_id):
    rows = node.client.get("/api/identity/accounts", headers=node.key).json()
    return next(row for row in rows if row["id"] == str(account_id))


def change_link(node, account_id, **changes):
    async def work(service):
        manager = service._settings_manager()
        link = await setup_links.load(manager, UUID(str(account_id)))
        for field, value in changes.items():
            setattr(link, field, value)
        await setup_links.save(manager, link)

    node.run(work)


# --- Getting back in ---------------------------------------------------------


def test_a_locked_out_member_gets_back_in_and_keeps_their_records(node):
    member = node.member()
    key = node.make_key("read", "write", account_id=UUID(member.id))
    by_key = {"Authorization": f"Bearer {key.token}"}
    made = member.send(
        "POST",
        "/api/okw/create",
        json={
            "content": {
                "name": "Ada's shop",
                "location": {"address": {"city": "Leeds"}},
                "facility_status": "Active",
            }
        },
    )
    assert made.status_code in (200, 201), made.text
    did = member.me()["subject_did"]

    token = token_for(node, account_id=member.id)
    # Creating a link changes nothing for the person it is about.
    assert member.me()["account_id"] == member.id
    assert node.client.get("/api/identity/whoami", headers=by_key).status_code == 200
    found = check(node, token).json()
    assert (found["kind"], found["username"]) == ("reset", member.username)

    answer = use(node, token)
    assert answer.status_code == 200, answer.text
    assert (answer.json()["account_id"], answer.json()["did"]) == (member.id, did)
    assert answer.json()["key"] is None
    assert node.client.get("/api/identity/whoami").status_code == 200

    # Everything from before has ended, the old recovery code included.
    assert member.send("GET", "/api/identity/whoami").status_code == 401
    assert node.client.get("/api/identity/whoami", headers=by_key).status_code == 401
    node.client.cookies.clear()
    for code, status in (
        (member.recovery_code, 401),
        (answer.json()["recovery_code"], 200),
    ):
        spent = node.client.post(
            "/api/identity/recover", json={"code": code, "password": NEW}
        )
        assert spent.status_code == status

    member.sign_in(NEW)
    mine = member.send("GET", "/api/okw/search?mine=true").json()
    assert "Ada's shop" in json.dumps(mine)

    # And they can see that a link was used, and when.
    (link_use,) = member.me()["link_uses"]
    age = datetime.utcnow() - datetime.fromisoformat(link_use["at"])
    assert age < timedelta(minutes=1)
    assert link_use["by"] == "the node's admin key"
    assert node.member().me()["link_uses"] == []


def test_every_use_stays_visible_after_another_link(node):
    member = node.member()
    for _ in range(2):
        assert use(node, token_for(node, account_id=member.id)).status_code == 200
    member.sign_in(NEW)
    assert len(member.me()["link_uses"]) == 2


def test_the_member_sees_which_admin_made_the_link(node):
    member, admin = node.member(), node.admin(unlock=True)
    made = admin.send("POST", LINKS, json={"account_id": member.id})
    assert use(node, made.json()["token"]).status_code == 200
    member.sign_in(NEW)
    assert [use["by"] for use in member.me()["link_uses"]] == [admin.me()["name"]]


# --- Adding a person ---------------------------------------------------------


def test_an_added_person_sets_up_their_account_on_a_closed_node(node):
    node.run(lambda service: service.set_registration("closed"))
    made = create(node, display_name="Grace")
    assert made.status_code == 201, made.text
    account_id, token = made.json()["account_id"], made.json()["token"]
    assert made.json()["kind"] == "setup"

    row = account(node, account_id)
    assert (row["display_name"], row["link_kind"]) == ("Grace", "setup")

    async def identity(service):
        return await service._subject_did_for(UUID(account_id))

    assert node.run(identity) is None  # not before they use the link
    found = check(node, token).json()
    assert (found["display_name"], found["username"]) == ("Grace", None)

    username = name()
    answer = use(node, token, username=username, display_name="Grace H")
    assert answer.status_code == 200, answer.text
    assert answer.json()["recovery_code"]
    assert answer.json()["did"] == node.run(identity)
    grace = Browser(node.client, account_id, username, NEW)
    me = grace.me()
    assert (me["name"], me["permissions"]) == ("Grace H", ["read", "write"])
    assert account(node, account_id)["link_kind"] == "reset"


def test_an_account_that_only_had_a_key_keeps_it(node):
    registered = node.client.post(
        "/api/identity/register", json={"display_name": "Script user"}
    ).json()
    key = {"Authorization": f"Bearer {registered['key']['token']}"}
    assert account(node, registered["account_id"])["link_kind"] == "setup"
    token = token_for(node, account_id=registered["account_id"])
    answer = use(node, token, username=name())
    assert answer.json()["did"] == registered["did"]
    node.client.cookies.clear()
    assert node.client.get("/api/identity/whoami", headers=key).status_code == 200


def test_a_shielded_node_lets_an_added_person_in(node, monkeypatch):
    token = token_for(node, display_name="Grace")
    monkeypatch.setattr("src.config.settings.OHM_SECURITY_MODE", "shielded")
    body = {"token": token, "password": NEW, "username": name()}
    node.client.cookies.clear()
    assert node.client.post(f"{LINKS}/use", json=body).status_code == 403
    answer = node.client.post(f"https://testserver/v1{LINKS}/use", json=body)
    assert answer.status_code == 200, answer.text


# --- The first admin ---------------------------------------------------------


def test_the_first_admin_gets_the_role_by_using_the_link(node):
    made = create(node, first_admin=True)
    assert made.status_code == 201, made.text
    account_id, token = made.json()["account_id"], made.json()["token"]
    left = datetime.fromisoformat(made.json()["expires_at"]) - datetime.utcnow()
    assert timedelta(hours=23) < left <= timedelta(days=1)
    assert account(node, account_id)["admin"] is False  # not before it is used
    listed = node.client.get(LINKS, headers=node.key).json()
    assert [r["account_id"] for r in listed if r["admin"]] == [account_id]
    assert check(node, token).json()["admin"] is True

    username = name()
    weak = use(node, token, username=username, password="correct horse")
    assert weak.json()["reason"] == "password_too_short"
    assert account(node, account_id)["admin"] is False
    assert use(node, token, username=username, display_name="Ada").status_code == 200

    ada = Browser(node.client, account_id, username, NEW)
    assert (ada.me()["admin_role"], ada.unlocked) == (True, False)
    assert ada.unlock(NEW).status_code == 204
    assert ada.send("GET", "/api/storage/config").status_code == 200


def test_there_is_no_first_admin_link_once_the_node_has_an_admin(node):
    admin = node.admin()
    before = len(node.client.get("/api/identity/accounts", headers=node.key).json())
    answer = create(node, first_admin=True)
    assert answer.status_code == 409
    assert "already has an admin" in answer.json()["detail"]
    after = len(node.client.get("/api/identity/accounts", headers=node.key).json())
    assert after == before

    # One who cannot sign in does not count.
    disabled = node.client.post(
        f"/api/identity/accounts/{admin.id}/disable", headers=node.key
    )
    assert disabled.status_code == 200, disabled.text
    assert create(node, first_admin=True).status_code == 201


def test_asking_again_replaces_the_link_and_not_the_account(node):
    first = create(node, first_admin=True).json()
    second = create(node, first_admin=True).json()
    assert second["account_id"] == first["account_id"]
    assert check(node, first["token"]).json()["reason"] == "setup_link_unknown"
    change_link(node, first["account_id"], expires_at=datetime.utcnow())
    third = create(node, first_admin=True).json()
    assert third["account_id"] == first["account_id"]
    assert use(node, third["token"], username=name()).status_code == 200


def test_an_ordinary_link_for_that_account_does_not_make_an_admin(node):
    account_id = create(node, first_admin=True).json()["account_id"]
    token = token_for(node, account_id=account_id)
    assert check(node, token).json()["admin"] is False
    assert use(node, token, username=name()).status_code == 200
    assert account(node, account_id)["admin"] is False


# --- A link that does not work -----------------------------------------------


def _used(node, member, token):
    assert use(node, token).status_code == 200
    return token


def _expired(node, member, token):
    change_link(node, member.id, expires_at=datetime.utcnow())
    return token


def _revoked(node, member, token):
    path = f"{LINKS}/{member.id}/revoke"
    assert node.client.post(path, headers=node.key).status_code == 200
    return token


def _replaced(node, member, token):
    token_for(node, account_id=member.id)
    return token


@pytest.mark.parametrize(
    "spoil, reason",
    [
        (_used, "setup_link_used"),
        (_expired, "setup_link_expired"),
        (_revoked, "setup_link_revoked"),
        (_replaced, "setup_link_unknown"),
        (lambda node, member, token: token[:-3], "setup_link_unknown"),
        (lambda node, member, token: "nonsense", "setup_link_unknown"),
        (
            lambda node, member, token: f"{uuid4().hex}.{token.split('.')[1]}",
            "setup_link_unknown",
        ),
    ],
    ids=["used", "expired", "revoked", "replaced", "cut", "nonsense", "other"],
)
def test_a_link_that_no_longer_works_says_why(node, spoil, reason):
    member = node.member()
    token = spoil(node, member, token_for(node, account_id=member.id))
    for answer in (check(node, token), use(node, token, password="another long one")):
        assert (answer.status_code, answer.json()["reason"]) == (403, reason)


def test_a_refused_try_does_not_spend_the_link(node):
    taken = node.member().username
    token = token_for(node, display_name="Grace")
    for body, reason in (
        ({"username": taken}, "username_taken"),
        ({"username": "a b"}, "username_invalid"),
        ({}, "username_invalid"),
        ({"username": name(), "password": "short"}, "password_too_short"),
    ):
        answer = use(node, token, **body)
        assert answer.json()["reason"] == reason, answer.text
    assert use(node, token, username=name()).status_code == 200


def test_an_admin_needs_a_password_good_enough_for_an_admin(node):
    admin = node.admin()
    token = token_for(node, account_id=admin.id)
    assert check(node, token).json()["admin"] is True
    answer = use(node, token, password="correct horse")
    assert answer.json()["reason"] == "password_too_short"
    assert use(node, token).status_code == 200
    admin.sign_in(NEW)
    me = admin.me()
    assert (me["admin_role"], "admin" in me["permissions"]) == (True, False)


def test_a_fault_while_choosing_a_username_leaves_the_account(node, monkeypatch):
    """Sign-up deletes what it began. This account was there before."""
    registered = node.client.post(
        "/api/identity/register", json={"display_name": "Script user"}
    ).json()
    token = token_for(node, account_id=registered["account_id"])
    username = name()

    async def storage(service):
        return service._settings_manager()

    manager = node.run(storage)
    real = manager.put_object

    async def broken(key, *args, **kwargs):
        if key.startswith("auth/usernames"):
            raise OSError("down")
        return await real(key, *args, **kwargs)

    with monkeypatch.context() as outage:
        outage.setattr(manager, "put_object", broken)
        assert use(node, token, username=username).status_code == 500
    row = account(node, registered["account_id"])
    assert (row["username"], row["link_kind"]) == (None, "setup")
    assert use(node, token, username=username).status_code == 200


def test_a_try_that_broke_half_way_can_be_sent_again(node, monkeypatch):
    token = token_for(node, display_name="Grace")
    body = {"username": name(), "display_name": "Grace"}

    async def broken(*_):
        raise OSError("down")

    with monkeypatch.context() as outage:
        outage.setattr(setup_links, "save", broken)
        assert use(node, token, **body).status_code == 500
    assert use(node, token, **body).status_code == 200


# --- Who can make one --------------------------------------------------------


def test_only_an_admin_who_just_entered_their_password_can_make_one(node):
    member = node.member()
    coordinator = node.member()
    did = coordinator.me()["subject_did"]
    node.client.post(
        "/api/identity/coordinate", headers=node.key, json={"subject_did": did}
    )
    locked, unlocked, earlier = node.admin(), node.admin(unlock=True), node.admin()
    earlier.unlock()
    node.rewind(earlier, AUTH_ADMIN_UNLOCKS_PREFIX, admin_role.RECENT_PASSWORD)

    def ask(browser):
        answer = browser.send("POST", LINKS, json={"account_id": member.id})
        return answer.status_code, answer.json().get("reason")

    assert ask(member) == ask(coordinator) == (403, None)
    assert ask(locked) == ask(earlier) == (403, NEEDED)
    assert ask(unlocked) == (201, None)


def test_who_a_link_cannot_be_made_for(node):
    disabled = node.member()
    node.client.post(f"/api/identity/accounts/{disabled.id}/disable", headers=node.key)

    async def space(service):
        data = AccountCreate(display_name="Lab", kind=AccountKind.SPACE)
        return (await service.create_account(data)).id

    space_id = node.run(space)
    for account_id, status in (
        (disabled.id, 409),
        (space_id, 409),
        (ROOT_ACCOUNT_ID, 404),
        (uuid4(), 404),
    ):
        answer = create(node, account_id=str(account_id))
        assert answer.status_code == status, answer.text
    assert account(node, disabled.id)["link_kind"] is None
    assert account(node, space_id)["link_kind"] is None
    for body in (
        {},
        {"account_id": disabled.id, "display_name": "Both"},
        {"account_id": disabled.id, "first_admin": True},
    ):
        assert create(node, **body).status_code == 422


def test_disabling_an_account_stops_its_link(node):
    member = node.member()
    token = token_for(node, account_id=member.id)
    node.client.post(f"/api/identity/accounts/{member.id}/disable", headers=node.key)
    answer = use(node, token)
    assert (answer.status_code, answer.json()["reason"]) == (403, "account_disabled")


def test_links_are_listed_without_their_secret(node):
    member = node.member()
    token = token_for(node, account_id=member.id, ttl_days=3)

    def row():
        answer = node.client.get(LINKS, headers=node.key)
        secret = token.split(".")[1]
        assert secret not in answer.text and "digest" not in answer.text
        return next(r for r in answer.json() if r["account_id"] == member.id)

    assert (row()["status"], row()["display_name"]) == ("waiting", "Ada")
    left = datetime.fromisoformat(row()["expires_at"]) - datetime.utcnow()
    assert timedelta(days=2, hours=23) < left <= timedelta(days=3)
    _revoked(node, member, token)
    assert row()["status"] == "revoked"


def test_an_account_waiting_for_its_person_is_not_called_unused(node):
    waiting = create(node, display_name="Grace").json()["account_id"]

    def unused():
        path = "/api/identity/accounts?unused=true"
        return {r["id"] for r in node.client.get(path, headers=node.key).json()}

    assert waiting not in unused()
    change_link(node, waiting, expires_at=datetime.utcnow())
    assert waiting in unused()


# --- What the operator sees --------------------------------------------------


def test_links_are_logged_and_counted_and_never_give_the_secret_away(node, log):
    def today():
        rows = node.client.get("/api/identity/signup-stats", headers=node.key).json()
        return rows[0]

    before = today()
    member = node.member()
    reset = token_for(node, account_id=member.id)
    setup = token_for(node, display_name="Grace")
    username = name()
    check(node, reset)
    assert use(node, reset).status_code == 200
    assert use(node, setup, username=username).status_code == 200
    # Nobody gets as far as sending the form, so opening the link has to count.
    check(node, setup)
    after = today()

    def grew(action, outcome):
        return after[action][outcome] - before[action][outcome]

    assert (grew("recovery", "succeeded"), grew("recovery", "refused")) == (1, 0)
    # The member registered too.
    assert (grew("sign_up", "succeeded"), grew("sign_up", "refused")) == (2, 1)
    assert after["sign_up"]["reasons"]["setup_link_used"] >= 1

    text = log.getvalue()
    for expected in (
        f"Created a reset link for account {member.id}",
        f"Account {member.id} was opened with a reset link",
        "Account attempt: setup_link succeeded",
        "Account attempt: setup_link refused (setup_link_used)",
    ):
        assert expected in text, expected
    for private in (reset, setup, setup.split(".")[1], username, NEW, "Grace"):
        assert private not in text


def test_the_stored_link_does_not_hold_the_secret(node):
    member = node.member()
    token = token_for(node, account_id=member.id)

    async def stored(service):
        manager = service._settings_manager()
        key = f"{setup_links.AUTH_SETUP_LINKS_PREFIX}/{member.id}.json"
        return (await manager.get_object(key)).decode()

    assert token.split(".")[1] not in node.run(stored)
    assert AUTH_ACCOUNTS_PREFIX not in token

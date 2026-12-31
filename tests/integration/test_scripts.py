"""A script is an account of its own, with one key that expires.

Its records belong to the account, so they outlast any key it is given.
"""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from src.config.security_policy import get_security_policy
from src.core.services.auth_service import AuthenticationService
from tests.integration.test_admin_role import (  # noqa: F401
    log,
    node,
)
from tests.record_fixtures import okh_manifest_dict, okw_facility_dict

pytestmark = pytest.mark.integration

SCRIPTS = "/api/identity/scripts"
KEYS = "/api/identity/keys"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def add(node, access="write", **more):
    answer = node.client.post(
        SCRIPTS, json={"name": "importer", "access": access, **more}, headers=node.key
    )
    assert answer.status_code == 201, answer.text
    return answer.json()


def replace(node, script, **body):
    return node.client.post(
        f"{SCRIPTS}/{script['id']}/replace-key", json=body, headers=node.key
    )


def disable(node, account_id):
    return node.client.post(f"{SCRIPTS}/{account_id}/disable", headers=node.key)


def listed(node, script):
    answer = node.client.get(SCRIPTS, headers=node.key)
    assert answer.status_code == 200, answer.text
    (found,) = [s for s in answer.json() if s["id"] == script["id"]]
    return found


def days_left(script):
    left = datetime.fromisoformat(script["key_expires_at"]) - datetime.utcnow()
    return round(left / timedelta(days=1))


def whoami(node, token):
    return node.client.get("/api/identity/whoami", headers=bearer(token))


def make_facility(node, headers, **more):
    content = {**okw_facility_dict(), "id": str(uuid4()), **more}
    made = node.client.post(
        "/api/okw/create", json={"content": content}, headers=headers
    )
    assert made.status_code == 201, made.text
    return f"/api/okw/{content['id']}", content


def test_two_scripts_cannot_change_each_others_records(node):  # noqa: F811
    ours, theirs = (bearer(add(node)["token"]) for _ in range(2))
    path, content = make_facility(node, ours)
    renamed = {**content, "name": "Renamed"}

    assert node.client.put(path, json=renamed, headers=theirs).status_code in (403, 404)
    assert node.client.delete(path, headers=theirs).status_code in (403, 404)
    assert node.client.put(path, json=renamed, headers=ours).status_code == 200
    assert node.client.get(path, headers=ours).json()["name"] == "Renamed"
    assert node.client.delete(path, headers=ours).status_code == 200


def test_replacing_a_key_keeps_the_scripts_records(node):  # noqa: F811
    script = add(node, days=30)
    path, content = make_facility(node, bearer(script["token"]))

    answer = replace(node, script)
    assert answer.status_code == 200, answer.text
    new = answer.json()
    assert new["id"] == script["id"]
    assert (new["access"], days_left(new)) == ("write", 30)

    assert whoami(node, script["token"]).status_code == 401
    assert (
        node.client.put(path, json=content, headers=bearer(new["token"])).status_code
        == 200
    )
    assert node.client.delete(path, headers=bearer(new["token"])).status_code == 200
    assert days_left(replace(node, script, days=60).json()) == 60


def test_it_reads_what_a_member_can(node):  # noqa: F811
    member = node.member()
    record_id = str(uuid4())
    made = member.send(
        "POST",
        "/api/okh/create",
        json={"content": {**okh_manifest_dict(), "id": record_id}},
    )
    assert made.status_code == 201, made.text
    path = f"/api/okh/{record_id}"
    reader = bearer(add(node, "read")["token"])
    assert node.client.get(path, headers=reader).status_code == 404

    member.send("PUT", f"{path}/visibility", json={"visibility": "members"})
    assert node.client.get(path, headers=reader).status_code == 200
    refused = node.client.post(
        "/api/okh/create", json={"content": okh_manifest_dict()}, headers=reader
    )
    assert refused.status_code == 403
    member.send("DELETE", path)


def test_a_key_lasts_as_long_as_the_node_allows(node):  # noqa: F811
    longest = get_security_policy().key_ttl_days
    assert days_left(add(node)) == longest
    body = {"name": "importer", "access": "read", "days": longest + 1}
    answer = node.client.post(SCRIPTS, json=body, headers=node.key)
    assert answer.status_code == 422
    assert f"at most {longest} days" in answer.text


@pytest.mark.parametrize(
    "body",
    [
        {"name": "  ", "access": "read"},
        {"name": "importer", "access": "admin"},
        {"name": "importer", "access": "read", "days": 0},
    ],
)
def test_what_a_script_cannot_be_made_with(node, body):  # noqa: F811
    answer = node.client.post(SCRIPTS, json=body, headers=node.key)
    assert answer.status_code == 422


def test_its_key_cannot_make_or_extend_keys(node):  # noqa: F811
    """Or it could outlive its expiry, a replacement, or its access."""
    script = add(node, "read")
    own = bearer(script["token"])
    key_id = whoami(node, script["token"]).json()["key_id"]

    made = node.client.post(
        KEYS, json={"name": "more", "permissions": ["read", "write"]}, headers=own
    )
    assert made.status_code == 409
    for headers in (own, node.key):
        renewed = node.client.post(f"{KEYS}/{key_id}/renew", headers=headers)
        assert renewed.status_code == 409


def test_it_cannot_be_an_admin_coordinate_or_sign_in(node):  # noqa: F811
    script = add(node)
    admin_key = {
        "name": "k",
        "permissions": ["admin"],
        "account_id": script["id"],
    }
    refused = {
        "an admin key": (KEYS, admin_key),
        "an identity": (
            "/api/identity/identities",
            {"account_id": script["id"], "display_name": "x"},
        ),
        "a setup link": ("/api/identity/setup-links", {"account_id": script["id"]}),
    }
    for what, (path, body) in refused.items():
        answer = node.client.post(path, json=body, headers=node.key)
        assert answer.status_code == 409, f"{what}: {answer.text}"
    assert node.change("PUT", script["id"]).status_code == 409
    assert whoami(node, script["token"]).json()["subject_did"] is None


def test_only_the_scripts_page_makes_one(node):  # noqa: F811
    answer = node.client.post(
        "/api/identity/accounts",
        json={"display_name": "importer", "kind": "service"},
        headers=node.key,
    )
    assert answer.status_code == 422


def test_it_is_not_a_member(node):  # noqa: F811
    script = add(node)
    path, _ = make_facility(node, bearer(script["token"]))
    ids = node.run(lambda service: service.member_account_ids())
    assert script["id"] not in ids
    inventory = node.client.get("/api/identity/members", headers=node.key)
    assert inventory.status_code == 200
    assert "importer" not in inventory.text
    node.client.delete(path, headers=bearer(script["token"]))


def test_disabling_stops_it(node):  # noqa: F811
    script = add(node)
    assert disable(node, script["id"]).status_code == 200
    assert whoami(node, script["token"]).status_code == 401
    assert listed(node, script)["disabled"]
    assert replace(node, script).status_code == 409


def test_a_person_is_not_a_script(node):  # noqa: F811
    member = node.member()
    assert disable(node, member.id).status_code == 404
    assert replace(node, {"id": member.id}).status_code == 404
    assert member.me()["account_id"] == member.id


def test_a_script_whose_key_was_revoked_can_have_another(node):  # noqa: F811
    script = add(node, "read")
    key_id = whoami(node, script["token"]).json()["key_id"]
    node.client.delete(f"{KEYS}/{key_id}", headers=node.key)

    found = listed(node, script)
    assert (found["key_expires_at"], found["access"]) == (None, "read")
    assert replace(node, script).json()["access"] == "read"


def test_a_failed_replacement_leaves_the_old_key_working(
    node, monkeypatch  # noqa: F811
):
    script = add(node)

    async def broken(*_):
        raise RuntimeError("storage is down")

    with monkeypatch.context() as patch:
        patch.setattr(AuthenticationService, "_create_key", broken)
        assert replace(node, script).status_code == 500
    assert whoami(node, script["token"]).status_code == 200


def test_only_an_admin_manages_scripts(node):  # noqa: F811
    script = add(node)
    member, admin = node.member(), node.admin()
    body = {"name": "importer", "access": "read"}
    for method, path in (
        ("GET", SCRIPTS),
        ("POST", SCRIPTS),
        ("POST", f"{SCRIPTS}/{script['id']}/replace-key"),
        ("POST", f"{SCRIPTS}/{script['id']}/disable"),
    ):
        json = None if method == "GET" else body
        assert member.send(method, path, json=json).status_code == 403
        assert admin.send(method, path, json=json).status_code == 403  # locked
        own = bearer(script["token"])
        assert (
            node.client.request(method, path, json=json, headers=own).status_code == 403
        )
    admin.unlock()
    assert admin.send("POST", SCRIPTS, json=body).status_code == 201


def test_the_key_list_names_each_keys_owner_to_an_admin(node):  # noqa: F811
    member, script = node.member(), add(node)
    made = member.send("POST", KEYS, json={"name": "laptop"})
    assert made.status_code == 201, made.text

    keys = node.client.get(KEYS, headers=node.key).json()
    owners = [k["owner"] for k in keys]
    assert {"id": member.id, "name": "Ada", "kind": "person"} in owners
    assert {"id": script["id"], "name": "importer", "kind": "service"} in owners
    # The key this test uses belongs to the node itself, which has no stored account
    root = "00000000-0000-0000-0000-000000000001"
    assert {"id": root, "name": None, "kind": None} in owners


def test_each_change_is_logged_and_the_key_is_not(node, log):  # noqa: F811
    script = add(node)
    new = replace(node, script).json()
    disable(node, script["id"])
    written = log.getvalue()
    for line in (
        f"Added script {script['id']}",
        f"Replaced the key of script {script['id']}",
        f"Disabled account {script['id']}",
    ):
        assert line in written
    assert script["token"] not in written and new["token"] not in written

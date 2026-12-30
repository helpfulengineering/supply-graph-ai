"""What an operator can read about sign-ups, produced through the real API."""

import asyncio
import json

import pytest

from src.core.api import account_attempts
from src.core.auth.attempt_counts import AttemptCounts
from src.core.auth.login_limit import clear_login_attempts
from src.core.errors.metrics import get_metrics_tracker
from src.core.models.auth import APIKeyCreate
from src.core.services.auth_service import AuthenticationService
from src.core.storage.constants import ATTEMPT_COUNTS_PREFIX
from tests.integration.test_refusal_reasons import NAME, PASSWORD, Node

pytestmark = pytest.mark.integration


async def _manager():
    return (await AuthenticationService.get_instance())._settings_manager()


async def _stored():
    manager = await _manager()
    prefix = f"{ATTEMPT_COUNTS_PREFIX}/"
    keys = [obj["key"] async for obj in manager.list_objects(prefix=prefix)]
    return {key: json.loads(await manager.get_object(key)) for key in keys}


async def _wipe():
    manager = await _manager()
    for key in await _stored():
        await manager.delete_object(key)


@pytest.fixture
def node(client, monkeypatch):
    clear_login_attempts()
    client.portal.call(account_attempts.finish_saving)
    client.portal.call(_wipe)
    monkeypatch.setattr(account_attempts, "COUNTS", AttemptCounts())
    monkeypatch.setattr("src.core.api.routes.identity.COUNTS", account_attempts.COUNTS)
    yield Node(client, monkeypatch)
    client.portal.call(account_attempts.finish_saving)
    clear_login_attempts()
    client.cookies.clear()


def _opened(client, form, **headers):
    return client.post(
        "/api/identity/form-opened", json={"form": form}, headers=headers
    )


def _today(node):
    """Read as an admin. A coordinator has a test of their own."""
    wanted = APIKeyCreate(name="stats", permissions=["read", "admin"])
    token = node.call("create_api_key", wanted).token
    node.client.cookies.clear()
    answer = node.client.get(
        "/api/identity/signup-stats", headers={"authorization": f"Bearer {token}"}
    )
    assert answer.status_code == 200, answer.text
    (day,) = answer.json()
    return day


def test_a_day_at_the_door(node, client):
    for form in ("sign_up", "sign_up", "sign_in", "recovery"):
        assert _opened(client, form).status_code == 204
    code = node.sign_up().json()["recovery_code"]
    node.sign_up()
    node.sign_in()
    node.sign_in(password="not the password")
    node.recover(code)

    day = _today(node)
    assert day["sign_up"] == {
        "opened": 2,
        "succeeded": 1,
        "refused": 1,
        "failed": 0,
        "reasons": {"username_taken": 1},
    }
    assert day["sign_in"]["reasons"] == {"wrong_credentials": 1}
    assert day["sign_in"]["succeeded"] == 1
    assert day["recovery"]["opened"] == day["recovery"]["succeeded"] == 1
    assert (day["nobody_joined"], day["server_fault"]) == (False, False)


def test_a_broken_node_is_flagged_and_the_counts_survive(node, client, monkeypatch):
    with pytest.MonkeyPatch.context() as outage:
        Node(client, outage).break_storage("auth/usernames")
        assert node.sign_up().status_code >= 500
    client.portal.call(account_attempts.finish_saving)

    # What a new process would read.
    monkeypatch.setattr("src.core.api.routes.identity.COUNTS", AttemptCounts())
    day = _today(node)
    assert day["sign_up"]["reasons"] == {"server_fault": 1}
    assert (day["nobody_joined"], day["server_fault"]) == (True, True)


def test_a_count_that_cannot_be_stored_does_not_stop_anyone(node):
    node.break_storage(ATTEMPT_COUNTS_PREFIX)
    assert node.sign_up().status_code == 201
    assert node.sign_in().status_code == 200


def test_stopping_waits_for_counts_still_being_stored(node, client):
    async def stop_during_a_slow_save():
        manager = await _manager()
        store = manager.put_object

        async def slow(*args, **kwargs):
            await asyncio.sleep(0.2)
            await store(*args, **kwargs)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(manager, "put_object", slow)
            account_attempts.count("sign_up", "opened")
            await asyncio.sleep(0.05)
            await account_attempts.finish_saving()
        return await _stored()

    assert list(client.portal.call(stop_during_a_slow_save).values()) == [
        {"sign_up/opened": 1}
    ]


def test_nothing_stored_says_who(node, client):
    node.sign_up()
    node.sign_in()
    client.portal.call(account_attempts.finish_saving)
    stored = json.dumps(client.portal.call(_stored))
    assert "sign_up/succeeded" in stored
    for private in (node.username, NAME, PASSWORD, "testclient"):
        assert private not in stored


def test_only_the_three_forms_can_be_counted(client):
    assert _opened(client, "zebra").status_code == 422


def test_another_site_cannot_add_to_the_counts(client):
    refused = _opened(client, "sign_up", origin="https://elsewhere.example")
    assert refused.status_code == 403


def test_a_member_cannot_read_them(node, client):
    node.sign_up()  # leaves the new member's session cookie
    assert client.get("/api/identity/signup-stats").status_code == 403
    client.cookies.clear()
    assert client.get("/api/identity/signup-stats").status_code == 401


def test_the_metrics_name_routes_not_records(client):
    client.get("/api/okh/11111111-1111-4111-8111-111111111111")
    client.get("/wp-login.php")
    endpoints = get_metrics_tracker().get_endpoint_metrics()
    assert not [name for name in endpoints if "11111111" in name or "wp-" in name]
    assert "GET /v1/api/okh/{id}" in endpoints
    assert "GET (no route)" in endpoints

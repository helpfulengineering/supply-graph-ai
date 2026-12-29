"""Who may use the language model, for each caller and each setting."""

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from src.core.api.dependencies import get_optional_user, require_admin_strict
from src.core.llm import access
from src.core.llm.access import LLMAccess
from src.core.llm.availability import resolve_llm_availability
from src.core.models.auth import AuthenticatedUser
from src.core.services.storage_service import StorageService
from src.core.storage import node_settings
from src.core.storage.base import StorageConfig

pytestmark = pytest.mark.unit

OFF, MEMBERS, EVERYONE = LLMAccess.OFF, LLMAccess.MEMBERS, LLMAccess.EVERYONE


@pytest_asyncio.fixture
async def storage(tmp_path, monkeypatch):
    service = StorageService()
    await service.configure(StorageConfig(provider="local", bucket_name=str(tmp_path)))
    monkeypatch.setattr(StorageService, "_instance", service)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.delenv("GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM", raising=False)
    return service.manager


async def _why(signed_in: bool):
    """None when the model would run, else the reason it would not."""
    return (await resolve_llm_availability(signed_in=signed_in)).reason


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "setting, signed_out, signed_in",
    [
        (OFF, "disabled", "disabled"),
        (MEMBERS, "needs_account", None),
        (EVERYONE, None, None),
    ],
)
async def test_the_table_in_the_guide(storage, setting, signed_out, signed_in):
    await access.save(setting, 20)
    assert await _why(signed_in=False) == signed_out
    assert await _why(signed_in=True) == signed_in


@pytest.mark.asyncio
async def test_members_is_the_default(storage):
    assert (await access.in_force()).access is MEMBERS


@pytest.mark.asyncio
async def test_the_kill_switch_beats_the_setting(storage, monkeypatch):
    await access.save(EVERYONE, 20)
    monkeypatch.setenv("LLM_ENABLED", "false")
    policy = await access.in_force()
    assert (policy.access, policy.locked_by) == (OFF, "LLM_ENABLED")
    assert await _why(signed_in=True) == "disabled"


@pytest.mark.asyncio
async def test_requiring_an_account_rules_out_everyone(storage, monkeypatch):
    await access.save(EVERYONE, 20)
    monkeypatch.setenv("GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM", "true")
    policy = await access.in_force()
    assert policy.access is MEMBERS and not policy.everyone_allowed


@pytest.mark.asyncio
async def test_not_requiring_one_is_only_where_a_node_starts(storage, monkeypatch):
    monkeypatch.setenv("GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM", "false")
    assert (await access.in_force()).access is EVERYONE
    await access.save(MEMBERS, 20)
    assert (await access.in_force()).access is MEMBERS


@pytest.mark.asyncio
async def test_a_setting_that_cannot_be_read_spends_nothing(storage):
    await storage.put_object("node-settings/llm-access.json", b"{not json")
    assert await _why(signed_in=True) == "disabled"


@pytest.mark.asyncio
async def test_signed_out_runs_stop_at_the_limit(storage):
    await access.save(EVERYONE, 3)
    assert await access.reserve_signed_out_runs(2)
    assert not await access.reserve_signed_out_runs(2), "only one is left"
    assert await access.reserve_signed_out_runs(1), "a refusal takes none"
    assert await access.signed_out_runs_today() == 3


@pytest.mark.asyncio
async def test_yesterdays_runs_do_not_count_and_are_cleared(storage):
    await access.save(EVERYONE, 1)
    old = "llm/signed-out-runs/2020-01-01/a.json"
    await storage.put_object(old, b"{}")
    assert await access.reserve_signed_out_runs(1)
    with pytest.raises(FileNotFoundError):
        await storage.get_object(old)


@pytest.mark.asyncio
async def test_no_count_means_no_run(storage, monkeypatch):
    async def broken(*args, **kwargs):
        raise OSError("storage is down")

    await access.save(EVERYONE, 20)
    monkeypatch.setattr(storage, "put_object", broken)
    assert not await access.reserve_signed_out_runs(1)


# --- Through the API ---------------------------------------------------------


@pytest.fixture
def client(storage):
    """A client whose caller is ``client.user``, None for a signed-out visitor."""
    from src.core.main import api_v1

    app = FastAPI()
    app.mount("/v1", api_v1)
    http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://node"
    )
    http.user = None
    api_v1.dependency_overrides[get_optional_user] = lambda: http.user
    yield http
    api_v1.dependency_overrides.pop(get_optional_user, None)
    api_v1.dependency_overrides.pop(require_admin_strict, None)


def _person(*permissions):
    from uuid import uuid4

    return AuthenticatedUser(
        key_id=uuid4(), name="p", permissions=list(permissions), account_id=uuid4()
    )


@pytest.mark.asyncio
async def test_a_visitor_is_told_before_the_run(client):
    state = (await client.get("/v1/api/llm/access")).json()
    assert (state["will_run"], state["reason"]) == (False, "needs_account")
    client.user = _person("read", "write")
    state = (await client.get("/v1/api/llm/access")).json()
    assert (state["will_run"], state["reason"]) == (True, None)


@pytest.mark.asyncio
async def test_a_visitor_at_the_limit_is_offered_another_way(client):
    await access.save(EVERYONE, 1)
    assert await access.reserve_signed_out_runs(1)
    state = (await client.get("/v1/api/llm/access")).json()
    assert (state["will_run"], state["reason"]) == (False, "daily_limit")

    refused = await client.post(
        "/v1/api/okh/generate-from-url/jobs",
        json={"urls": ["https://github.com/a/b"]},
    )
    assert refused.status_code == 401
    assert "used up for today" in refused.text and "no_llm" in refused.text


@pytest.mark.asyncio
async def test_only_an_admin_changes_it(client):
    url = "/v1/api/llm/access"
    assert (await client.put(url, json={"access": "off"})).status_code == 401

    from src.core.main import api_v1

    api_v1.dependency_overrides[require_admin_strict] = lambda: _person("admin")
    changed = await client.put(
        url, json={"access": "everyone", "signed_out_runs_per_day": 5}
    )
    assert changed.status_code == 200, changed.text
    assert (await access.in_force()).signed_out_runs_per_day == 5
    kept = await client.put(url, json={"access": "off"})
    assert kept.json()["signed_out_runs_per_day"] == 5


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "variable, value, asked",
    [
        ("LLM_ENABLED", "false", "members"),
        ("GENERATE_FROM_URL_REQUIRE_AUTH_FOR_LLM", "true", "everyone"),
    ],
)
async def test_the_server_says_what_holds_it(
    client, monkeypatch, variable, value, asked
):
    from src.core.main import api_v1

    api_v1.dependency_overrides[require_admin_strict] = lambda: _person("admin")
    monkeypatch.setenv(variable, value)
    refused = await client.put("/v1/api/llm/access", json={"access": asked})
    assert refused.status_code == 409
    assert variable in refused.text


@pytest.mark.asyncio
async def test_repair_documents_count_towards_the_limit(storage, tmp_path):
    """Reachable signed out only where writes are open, but it spends the same."""
    from src.core.api.routes.okh import _extract_repair_fields

    manual = tmp_path / "manual.txt"
    manual.write_text("Replace the belt.")
    await access.save(EVERYONE, 1)
    assert await access.reserve_signed_out_runs(1)
    result = await _extract_repair_fields([manual], use_llm=True, signed_in=False)
    assert any("used up" in note for note in result.notes)


# --- In the worker -----------------------------------------------------------


@pytest.mark.asyncio
async def test_a_job_carries_who_asked_and_the_worker_asks_again(storage, monkeypatch):
    """The setting may have changed since the job was queued."""
    from unittest.mock import MagicMock

    from src.core.jobs import generation_jobs

    delay = MagicMock()
    monkeypatch.setattr(generation_jobs.generate_from_url_task, "delay", delay)
    monkeypatch.setattr(generation_jobs, "enforce_job_capacity", lambda **_: None)
    generation_jobs.enqueue_generate_jobs(["https://github.com/a/b"], signed_in=True)
    assert delay.call_args.kwargs["signed_in"] is True

    await access.save(OFF, 20)
    assert await _why(signed_in=True) == "disabled"


@pytest.mark.asyncio
async def test_settings_are_shared_by_every_process(storage, tmp_path):
    await access.save(EVERYONE, 7)
    other = StorageService()
    await other.configure(StorageConfig(provider="local", bucket_name=str(tmp_path)))
    stored = await node_settings.read(other.manager, "llm-access")
    assert stored == {"access": "everyone", "signed_out_runs_per_day": 7}

"""`ohm llm access` shows and changes who may use the language model."""

import httpx
import pytest
from click.testing import CliRunner

from src.cli.base import CLIConfig, CLIContext
from src.cli.llm import llm_group

STATE = {
    "access": "members",
    "signed_out_runs_per_day": 20,
    "signed_out_runs_today": 0,
    "locked_by": None,
    "provider_connected": True,
}


@pytest.fixture
def run(monkeypatch):
    sent = []

    async def answer(self, method, url, **kwargs):
        assert url.endswith("/v1/api/llm/access")
        body = kwargs.get("json") or {}
        if method == "PUT":
            sent.append(body)
        return httpx.Response(
            200,
            json={**STATE, **{k: v for k, v in body.items() if v}},
            request=httpx.Request(method, url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "request", answer)

    def _run(*args, **kwargs):
        result = CliRunner().invoke(
            llm_group, ["access", *args], obj=CLIContext(CLIConfig()), **kwargs
        )
        return result, sent

    return _run


def test_it_shows_the_setting_and_changes_nothing(run):
    result, sent = run()
    assert "signed-in members" in result.output and not sent


def test_opening_it_to_everyone_asks_first(run):
    result, sent = run("--set", "everyone", input="n\n")
    assert "spend your language model budget" in result.output
    assert result.exit_code != 0 and not sent

    result, sent = run("--set", "everyone", "--daily-limit", "5", "--yes")
    assert sent == [{"access": "everyone", "signed_out_runs_per_day": 5}]
    assert "0 of 5" in result.output


def test_the_limit_alone_keeps_the_setting(run):
    _, sent = run("--daily-limit", "7")
    assert sent == [{"access": "members", "signed_out_runs_per_day": 7}]

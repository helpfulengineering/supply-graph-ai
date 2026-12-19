"""The CLI honours the documented OHM_SERVER_URL, and nothing named OME_ (#685).

`ohm system info` prints the server URL the CLI chose, so the choice is read
directly. Nothing here connects to anything, which matters: a developer's own
node is usually listening on the default localhost:8001, and a test that only
asked "did the call succeed" would pass by falling through to it.
"""

import pytest
from click.testing import CliRunner

from src.cli.main import cli

FROM_ENV = "http://env.example:9101"
FROM_FLAG = "http://flag.example:9102"
RETIRED = "http://retired.example:9103"
DEFAULT = "http://localhost:8001"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("OHM_SERVER_URL", raising=False)
    monkeypatch.delenv("OME_SERVER_URL", raising=False)


def _chosen_url(*flags):
    result = CliRunner().invoke(cli, [*flags, "system", "info"])
    assert result.exit_code == 0, result.output
    (line,) = [ln for ln in result.output.splitlines() if ln.startswith("Server URL:")]
    return line.removeprefix("Server URL:").strip()


def test_with_nothing_set_the_cli_uses_the_default():
    assert _chosen_url() == DEFAULT


def test_ohm_server_url_points_the_cli_at_a_node(monkeypatch):
    monkeypatch.setenv("OHM_SERVER_URL", FROM_ENV)

    assert _chosen_url() == FROM_ENV


def test_an_explicit_flag_beats_the_environment(monkeypatch):
    monkeypatch.setenv("OHM_SERVER_URL", FROM_ENV)

    assert _chosen_url("--server-url", FROM_FLAG) == FROM_FLAG


def test_the_retired_ome_name_is_ignored(monkeypatch):
    monkeypatch.setenv("OME_SERVER_URL", RETIRED)

    assert _chosen_url() == DEFAULT


def test_the_retired_ome_name_does_not_beat_the_documented_one(monkeypatch):
    monkeypatch.setenv("OHM_SERVER_URL", FROM_ENV)
    monkeypatch.setenv("OME_SERVER_URL", RETIRED)

    assert _chosen_url() == FROM_ENV

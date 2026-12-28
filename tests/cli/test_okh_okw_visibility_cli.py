"""CLI wiring tests for okh/okw create + visibility (Slice 4)."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner

from src.cli.main import cli
from src.cli.okh import okh_group
from src.cli.okw import okw_group


def test_okh_exposes_create_and_visibility():
    runner = CliRunner()
    result = runner.invoke(okh_group, ["--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "visibility" in result.output


def test_okh_create_has_author_flags():
    runner = CliRunner()
    result = runner.invoke(okh_group, ["create", "--help"])
    assert result.exit_code == 0
    assert "--author" in result.output
    assert "--on-behalf-of" in result.output


def test_okh_visibility_subgroup():
    runner = CliRunner()
    result = runner.invoke(okh_group, ["visibility", "--help"])
    assert result.exit_code == 0
    assert "show" in result.output
    assert "set" in result.output


def test_visibility_set_accepts_every_level():
    """The CLI's choices are the model's levels, so a new one cannot be API-only (#574)."""
    from src.core.models.visibility import VisibilityLevel

    for group in (okh_group, okw_group):
        cmd = group.commands["visibility"].commands["set"]
        [level] = [p for p in cmd.params if p.name == "level"]
        assert list(level.type.choices) == [v.value for v in VisibilityLevel]


@pytest.mark.parametrize(
    "args,request_args,request_kwargs",
    [
        (["show", "f1"], ("GET", "/api/okw/f1/inventory-visibility"), {}),
        (
            ["set", "f1", "members"],
            ("PUT", "/api/okw/f1/inventory-visibility"),
            {"json_data": {"inventory_visibility": "members"}},
        ),
    ],
)
def test_inventory_visibility_calls_its_endpoint(args, request_args, request_kwargs):
    with patch(
        "src.cli.base.APIClient.request", new=AsyncMock(return_value={"ok": True})
    ) as request:
        result = CliRunner().invoke(cli, ["okw", "inventory-visibility", *args])
    assert result.exit_code == 0, result.output
    request.assert_awaited_once_with(*request_args, **request_kwargs)


def test_visibility_set_takes_many_ids():
    """Several ids go to the bulk endpoint, POST …/visibility (#576)."""
    for group in (okh_group, okw_group):
        cmd = group.commands["visibility"].commands["set"]
        [ids] = [p for p in cmd.params if p.name == "ids"]
        assert ids.nargs == -1 and ids.required


def test_listing_offers_only_your_own_records():
    """`--mine` mirrors the API's mine=true filter (#576)."""
    runner = CliRunner()
    for group, command in (
        (okh_group, "list-manifests"),
        (okw_group, "list-facilities"),
    ):
        result = runner.invoke(group, [command, "--help"])
        assert result.exit_code == 0
        assert "--mine" in result.output


def test_okh_normalize_takes_a_file_and_an_output():
    """`ohm okh normalize` mirrors POST /api/okh/normalize (#562)."""
    cmd = okh_group.commands["normalize"]
    names = {p.name for p in cmd.params}
    assert {"manifest_file", "output"} <= names


def test_okw_exposes_create_visibility_and_disclosure():
    runner = CliRunner()
    result = runner.invoke(okw_group, ["--help"])
    assert result.exit_code == 0
    assert "create" in result.output
    assert "visibility" in result.output
    assert "disclosure" in result.output


def test_okw_create_has_author_flags():
    runner = CliRunner()
    result = runner.invoke(okw_group, ["create", "--help"])
    assert result.exit_code == 0
    assert "--author" in result.output
    assert "--on-behalf-of" in result.output


def test_okw_disclosure_subgroup():
    runner = CliRunner()
    result = runner.invoke(okw_group, ["disclosure", "--help"])
    assert result.exit_code == 0
    assert "show" in result.output
    assert "set" in result.output
    assert "preview" in result.output

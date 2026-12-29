"""``ohm match requirements --largest-part``, over the API and without a server."""

import json
from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner

from src.cli.main import cli
from tests.record_fixtures import okh_manifest_dict, okw_facility_dict


@pytest.fixture
def match(tmp_path):
    design = tmp_path / "design.json"
    record = {
        **okh_manifest_dict(),
        "manufacturing_processes": ["resin printing"],
        "parts": [{"name": "bracket", "tsdc": ["resin printing"]}],
    }
    design.write_text(json.dumps(record))

    def _match(*args):
        command = ["match", "requirements", str(design), "--domain", "manufacturing"]
        return CliRunner().invoke(cli, [*command, *args])

    return _match


def test_the_size_is_sent(match):
    request = AsyncMock(return_value={"data": {"solutions": []}})
    with patch("src.cli.base.APIClient.request", request):
        result = match("--largest-part", "12x12in")
    assert result.exit_code == 0, result.output
    assert request.await_args.kwargs["json_data"]["largest_part"] == {
        "length": 12,
        "width": 12,
        "unit": "in",
    }


@pytest.mark.parametrize("size", ["12", "12in", "axb", "0x12in", "1.2.3x4"])
def test_a_size_it_cannot_read_is_refused(match, size):
    result = match("--largest-part", size)
    assert result.exit_code != 0
    assert "is not a size like" in result.output


@pytest.mark.parametrize("depth", ["0", "1"])
def test_the_size_counts_without_a_server(match, tmp_path, depth):
    machine = {"equipment_type": "x", "manufacturing_process": "resin printing"}
    axes = {f"{axis}_travel": 300 for axis in "xyz"}
    shop = tmp_path / "shop.json"
    shop.write_text(
        json.dumps({**okw_facility_dict(), "equipment": [{**machine, **axes}]})
    )

    def matches(size):
        result = match(
            *("--facility-file", str(shop), "--max-depth", depth, "--json"),
            *("--largest-part", size),
        )
        assert result.exit_code == 0, result.output
        _, found, output = result.output.partition("\n{")
        if not found:
            assert "No matching facilities found" in result.output
            return False
        [solution] = json.loads("{" + output)["solutions"]
        return any(tree["confidence_score"] for tree in solution["all_trees"])

    assert matches("290x290x290mm")
    assert not matches("12x12in")

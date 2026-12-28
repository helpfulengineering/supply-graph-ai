"""Resin and carpentry processes, and which size check each process uses."""

import json

import pytest
from click.testing import CliRunner

from src.cli.taxonomy import taxonomy_group
from src.core.generation.services.process_inference_service import (
    ProcessInferenceService,
)
from src.core.taxonomy import taxonomy
from src.core.taxonomy.process_taxonomy import (
    ProcessDefinition,
    validate_definitions,
)


@pytest.mark.parametrize(
    "name",
    [
        "resin",
        "Resin printing",
        "resin 3D printing",
        "Resin printer",
        "MSLA",
        "LCD printing",
        "vat photopolymerization",
        "Vat photopolymerisation",
    ],
)
def test_resin_names_resolve_to_resin_printing(name):
    assert taxonomy.normalize(name) == "3d_printing_resin"


@pytest.mark.parametrize("process", ["3d_printing_sla", "3d_printing_dlp"])
def test_sla_and_dlp_are_kinds_of_resin_printing(process):
    assert taxonomy.get_ancestors(process) == ["3d_printing_resin", "3d_printing"]


@pytest.mark.parametrize(
    "name,process",
    [
        ("Carpentry", "carpentry"),
        ("woodworking", "carpentry"),
        ("Carpentry: Joinery", "carpentry_joinery"),
        ("Carpentry: Inlay", "carpentry_inlay"),
        ("Carpentry: Finishing", "carpentry_wood_finishing"),
        ("Carpentry: Wood Finishing", "carpentry_wood_finishing"),
        ("Carpentry: Carving", "carpentry_wood_carving"),
        ("Carpentry: Turning", "carpentry_wood_turning"),
        ("Woodturning", "carpentry_wood_turning"),
    ],
)
def test_carpentry_names(name, process):
    assert taxonomy.normalize(name) == process
    assert process == "carpentry" or taxonomy.get_parent(process) == "carpentry"


@pytest.mark.parametrize(
    "name,process",
    [
        ("finishing", "surface_finishing"),
        ("turning", "cnc_turning"),
        ("epoxy resin casting", "casting"),
        ("resin coating", "coating"),
    ],
)
def test_existing_names_are_not_captured_by_the_new_processes(name, process):
    assert taxonomy.normalize(name) == process


def test_every_display_name_resolves_to_its_own_process():
    for cid in taxonomy.get_all_canonical_ids():
        assert taxonomy.normalize(taxonomy.get_display_name(cid)) == cid


def test_resin_as_a_material_does_not_imply_resin_printing():
    infer = ProcessInferenceService().infer_from_text
    assert infer("Epoxy resin river table").processes == []


@pytest.mark.parametrize(
    "process,check",
    [
        ("3d_printing", "box"),
        ("3d_printing_sla", "box"),
        ("cnc_milling", "box"),
        ("cnc_turning", "turning"),
        ("laser_cutting", "sheet"),
        ("plasma_cutting", "sheet"),
        ("water_jet_cutting", "sheet"),
        ("vinyl_cutting", "sheet"),
        ("carpentry_wood_turning", "none"),
        ("not_a_process", "none"),
    ],
)
def test_size_check_is_inherited_from_the_parent(process, check):
    assert taxonomy.get_size_check(process) == check


def test_an_unknown_size_check_is_a_validation_error():
    errors = validate_definitions(
        [ProcessDefinition("foo", "Foo", size_check="sphere")]
    )
    assert len(errors) == 1
    assert "sphere" in errors[0]


def test_cli_list_shows_the_size_check():
    result = CliRunner().invoke(taxonomy_group, ["list", "--json"])
    by_id = {p["canonical_id"]: p for p in json.loads(result.output)}
    assert by_id["3d_printing_dlp"]["size_check"] == "box"

"""Every language model call asks who may use it.

An operator's "off" or "members only" is worth nothing if one route forgets to
ask. `resolve_llm_availability` is where the question is asked, and it makes
the caller say whether they are signed in. What it cannot stop is new code that
builds an `LLMService` and never asks, so each place that does is listed here
with the reason it is safe.
"""

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

_ASKS_FIRST = {
    "core/llm/provider_selection.py": "asks before building the service",
    "core/generation/engine.py": "only behind LayerConfig.is_llm_configured()",
    "core/generation/layers/heuristic.py": "only behind is_llm_configured()",
    "core/generation/layers/llm.py": "layer is added only by is_llm_configured()",
}
_NOT_A_RUN = {
    "core/main.py": "loads stored credentials at startup",
    "core/api/routes/llm.py": "status, and admin-only credential management",
    "cli/llm.py": "activates a provider; generation goes through provider_selection",
    "core/matching/llm_matcher.py": "nothing builds an LLMMatcher",
}


def _builds_a_service(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "LLMService":
            return True
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "get_instance"
            and isinstance(func.value, ast.Name)
            and func.value.id == "LLMService"
        ):
            return True
    return False


def test_every_place_that_builds_an_llm_service_is_accounted_for():
    found = {
        str(path.relative_to(_SRC))
        for path in _SRC.rglob("*.py")
        if _builds_a_service(path)
    }
    assert found == set(_ASKS_FIRST) | set(_NOT_A_RUN), (
        "Get the service from create_llm_service_with_selection(signed_in=...), "
        "or add the file here with the reason it needs no check."
    )


def test_nothing_builds_the_matcher_that_does_not_ask():
    users = [
        path
        for path in _SRC.rglob("*.py")
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "LLMMatcher"
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        )
    ]
    assert not users, "LLMMatcher makes its own service: have it ask first."

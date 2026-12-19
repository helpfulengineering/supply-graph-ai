"""The tools a gate runs come from the lockfile, not from whatever is newest (#687).

CI's quality job ran `uv pip install ruff black` after `uv sync`. Black was already
locked, so that line did nothing for it; ruff was in no manifest at all, so CI
installed the latest on every run while `make lint` used whatever ruff happened to
be on the contributor's PATH. A ruff release (0.17, rule F823) turned up an
`UnboundLocalError` that had sat in `main` unnoticed — the tool moved, the result
changed, and no line of the repo had. A red `main` blocks every PR, and one with
no diff behind it is slow to explain.

So two things are held here:

1. Every tool a workflow or the Makefile runs is in `uv.lock`, so an upgrade is a
   reviewed lockfile change and CI, `make` and a contributor's machine agree.
2. No workflow installs a package on top of the sync. That line is how an unlocked
   tool gets in; a tool that is locked does not need it, and one that is not
   should be added to the lockfile instead.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# Tools run by a gate that are not part of the application's own import graph.
GATE_TOOLS = ["ruff", "black", "bandit", "pytest-cov"]

_PIP_INSTALL = re.compile(r"^\s*(?:uv\s+)?pip\s+install\b")


def _locked() -> set[str]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    return {p["name"] for p in lock["package"]}


@pytest.mark.parametrize("tool", GATE_TOOLS)
def test_every_gate_tool_is_in_the_lockfile(tool: str) -> None:
    assert tool in _locked(), (
        f"{tool} is run by a gate but is not in uv.lock, so every run resolves "
        "the newest release. Declare it in pyproject.toml (the dev extra or the "
        "dev group) and run `uv lock`."
    )


def test_no_workflow_installs_a_package_on_top_of_the_sync() -> None:
    offenders = [
        f"{wf.name}:{n}: {line.strip()}"
        for wf in WORKFLOWS
        for n, line in enumerate(wf.read_text().splitlines(), start=1)
        if _PIP_INSTALL.match(line)
    ]
    assert not offenders, (
        "These install a package outside the lockfile; add it to pyproject.toml "
        "and `uv lock` instead:\n" + "\n".join(offenders)
    )

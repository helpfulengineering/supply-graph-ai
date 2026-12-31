"""The installer keeps the secrets it mints, and reuses them (#665).

`install.sh` minted a fresh admin key and encryption pair on every run and kept
none of them. Re-running it (the only upgrade path, since it refuses while the
containers exist) produced a node whose saved storage settings, encrypted with
the old pair, could no longer be read: the node fell back to local disk and
looked fine. These tests run the real script against a stand-in `docker`, so
they check what the node is actually started with and what is left on disk.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_INSTALLER = Path(__file__).resolve().parents[2] / "scripts" / "install.sh"

# `docker` records every call; `ps -q` answers as if the API container is up, so
# the health wait passes. `curl` succeeds, so the web health check does too.
_DOCKER = """#!/bin/sh
echo "$@" >> "$FAKE_DOCKER_LOG"
case "$1 $2" in
    "ps -q") echo abc123 ;;
    "exec -u") printf '%b\\n' "$FAKE_SETUP_LINK" ;;
esac
exit 0
"""
_CURL = "#!/bin/sh\nexit 0\n"


@pytest.fixture
def node(tmp_path):
    """A host: a fake docker on PATH, an empty home, and a data directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("docker", _DOCKER), ("curl", _CURL)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    return {
        "home": home,
        "data": tmp_path / "data",
        "log": tmp_path / "docker.log",
        "env": {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(home),
            "OHM_VERSION": "0.0.0",
            "OHM_DATA_DIR": str(tmp_path / "data"),
            "FAKE_DOCKER_LOG": str(tmp_path / "docker.log"),
        },
    }


def _install(node, **extra_env) -> subprocess.CompletedProcess:
    node["log"].write_text("")  # each run's docker calls, not the history
    return subprocess.run(
        ["sh", str(_INSTALLER)],
        env={**node["env"], **extra_env},
        capture_output=True,
        text=True,
        timeout=60,
    )


def _started_with(node) -> dict[str, str]:
    """The `-e NAME=value` pairs the API container was started with."""
    run = next(
        line
        for line in node["log"].read_text().splitlines()
        if line.startswith("run -d --name ohm-api ")
    )
    return {
        pair.split("=", 1)[0]: pair.split("=", 1)[1]
        for pair in run.split(" -e ")[1:]
        for pair in [pair.split(" ")[0]]
    }


def _secrets_file(node) -> Path:
    return node["home"] / ".ohm" / "ohm-secrets.env"


def test_a_first_install_saves_what_it_minted_where_only_its_user_can_read(node):
    result = _install(node)
    assert result.returncode == 0, result.stderr

    saved = _secrets_file(node)
    assert saved.exists()
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert stat.S_IMODE(saved.parent.stat().st_mode) == 0o700
    started = _started_with(node)
    for name in ("API_KEYS", "OHM_ENCRYPTION_SALT", "OHM_ENCRYPTION_PASSWORD"):
        assert f"{name}={started[name]}" in saved.read_text()
    # It tells the operator where the file is, and leaves the key there.
    assert str(saved) in result.stdout
    assert started["API_KEYS"] not in result.stdout


@pytest.mark.parametrize(
    "answer, says",
    [
        (
            "Setup link for account a1\\n  /setup#a1.secret\\n  Put your node's",
            "http://localhost:8080/setup#a1.secret\n",
        ),
        ("Error: This node already has an admin. An admin", "sign in as usual"),
        ("Error: No such command 'setup-link'.", "/settings/session"),
    ],
    ids=["first admin", "has an admin", "older image"],
)
def test_it_ends_with_the_way_in_that_this_node_has(node, answer, says):
    result = _install(node, FAKE_SETUP_LINK=answer)

    assert result.returncode == 0, result.stderr
    assert says in result.stdout
    ways_in = ("/setup#", "sign in as usual", "/settings/session")
    assert sum(way in result.stdout for way in ways_in) == 1


def test_the_secrets_are_not_kept_inside_the_directory_the_container_mounts(node):
    """The entrypoint chowns the mount on every start, and a backup of it would
    carry the keys next to the data they encrypt."""
    _install(node)

    assert not list(node["data"].rglob("*secrets*"))


def test_a_second_install_starts_the_node_with_the_same_secrets(node):
    _install(node)
    first = _started_with(node)

    result = _install(node)

    assert result.returncode == 0, result.stderr
    second = _started_with(node)
    for name in ("API_KEYS", "OHM_ENCRYPTION_SALT", "OHM_ENCRYPTION_PASSWORD"):
        assert second[name] == first[name]


def _a_node_installed_by_an_older_installer(node):
    """Saved storage settings in the data directory, and no secrets file."""
    settings = node["data"] / "config" / "storage-config.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("{}")


def test_it_will_not_mint_new_secrets_over_settings_it_cannot_read(node):
    """Fresh secrets would make the saved settings unreadable: the bug itself."""
    _a_node_installed_by_an_older_installer(node)

    result = _install(node)

    assert result.returncode != 0
    assert "run -d" not in node["log"].read_text()
    assert "OHM_ENCRYPTION_SALT" in result.stderr  # says how to supply them
    assert not _secrets_file(node).exists()


def test_secrets_the_operator_supplies_are_used_and_then_kept(node):
    """The way an existing node is brought under the installer: read the pair off
    the running container, pass it in once, and it is saved from then on."""
    _a_node_installed_by_an_older_installer(node)
    supplied = {
        "API_KEYS": "ohm_the-existing-key",
        "OHM_ENCRYPTION_SALT": "the-existing-salt",
        "OHM_ENCRYPTION_PASSWORD": "the-existing-password",
    }

    result = _install(node, **supplied)

    assert result.returncode == 0, result.stderr
    started = _started_with(node)
    assert {name: started[name] for name in supplied} == supplied
    assert _install(node).returncode == 0  # nothing supplied this time
    assert {name: _started_with(node)[name] for name in supplied} == supplied


def test_half_an_encryption_pair_is_refused(node):
    result = _install(node, OHM_ENCRYPTION_SALT="only-the-salt")

    assert result.returncode != 0
    assert "run -d" not in node["log"].read_text()


def test_an_incomplete_secrets_file_is_never_replaced_with_fresh_secrets(node):
    _install(node)
    kept = _secrets_file(node)
    kept.write_text("API_KEYS=ohm_only-this\n")

    result = _install(node)

    assert result.returncode != 0
    assert "run -d" not in node["log"].read_text()
    assert kept.read_text() == "API_KEYS=ohm_only-this\n"


def test_the_secrets_file_can_be_put_somewhere_else(node, tmp_path):
    """Where an operator keeps it (a mounted vault, a backed-up volume), and how
    the end-to-end check keeps its node's secrets out of the real home."""
    elsewhere = tmp_path / "vault" / "node.env"

    result = _install(node, OHM_SECRETS_FILE=str(elsewhere))

    assert result.returncode == 0, result.stderr
    assert elsewhere.exists()
    assert not _secrets_file(node).exists()

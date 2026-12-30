"""Global pytest configuration: lane markers, network guardrails, timeout diagnostics."""

from __future__ import annotations

import atexit
import os
import shutil
import socket
import sys
import tempfile
import threading
import traceback
from pathlib import Path

import pytest

# Force hermetic local storage for the entire test session, BEFORE any app module
# (and its import-time `load_dotenv()`) is imported by test collection. The
# project `.env` sets `STORAGE_PROVIDER=azure_blob` pointed at a live container;
# `load_dotenv()` uses override=False, so winning the race here keeps the whole
# suite off live Azure. Without this, integration/contract tests hit live storage
# — slow enough to trip the pytest timeout and hang `make ready`. Individual
# tests that exercise other providers still override via monkeypatch (env vars
# take precedence and `get_settings()` is uncached).
os.environ["STORAGE_PROVIDER"] = "local"

# And a store of its own. A relative LOCAL_STORAGE_PATH in `.env` is the
# checkout's `storage/`, which is a developer's real node: the suite left
# facilities in it, and once settings moved into storage a test that made
# sign-up invite-only made that node invite-only too.
os.environ["LOCAL_STORAGE_PATH"] = tempfile.mkdtemp(prefix="ohm-tests-")
atexit.register(shutil.rmtree, os.environ["LOCAL_STORAGE_PATH"], ignore_errors=True)

# The same for the node's own folder, which defaults to `~/.ohm/federation`. The
# suite left thousands of identities in it, and the app copies every one it finds
# there into storage at startup, so each run also paid for all the runs before.
os.environ["OHM_FEDERATION_DATA_DIR"] = tempfile.mkdtemp(prefix="ohm-tests-node-")
atexit.register(
    shutil.rmtree, os.environ["OHM_FEDERATION_DATA_DIR"], ignore_errors=True
)

# Same race, same reason, for the environment name. An unset or unrecognised
# ENVIRONMENT is production-like on purpose (src/config/schema.py fails closed),
# and `load_dotenv()` fills it from the project `.env` — which on a machine that
# also deploys is a real deployment's name. That turns on auth and rate limits
# and refuses default encryption: 88 failures about 401s and 429s that said
# nothing of why. CI pins ENVIRONMENT=test in the workflow; this gives a laptop
# the same footing. `setdefault`, not assignment: a developer who deliberately
# exports `development` keeps it, and one who exports `production` gets the
# readable failure in tests/unit/test_suite_environment.py rather than a silent
# override.
os.environ.setdefault("ENVIRONMENT", "test")

_TESTS_ROOT = Path(__file__).resolve().parent

_LANE_MARKERS = frozenset({"unit", "contract", "integration", "e2e", "benchmark"})

_LANE_BY_DIR = {
    "unit": _TESTS_ROOT / "unit",
    "contract": None,  # api + cli handled below
    "integration": _TESTS_ROOT / "integration",
}


def _lane_for_path(path: Path) -> str | None:
    rel = path.resolve()
    try:
        rel = rel.relative_to(_TESTS_ROOT)
    except ValueError:
        return None
    parts = rel.parts
    if not parts:
        return None
    top = parts[0]
    if top == "api" or top == "cli":
        return "contract"
    if top == "federation":
        return "unit"
    if top == "performance" or top == "services":
        return "unit"
    if top == "integration":
        return "integration"
    if top == "unit":
        return "unit"
    return None


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    for item in items:
        path = Path(str(item.fspath))
        existing = {mark.name for mark in item.iter_markers()}
        # Respect explicit lane markers (e.g. integration tests under tests/api/).
        if existing & _LANE_MARKERS:
            continue
        lane = _lane_for_path(path)
        if lane is None:
            continue
        if lane not in existing:
            item.add_marker(getattr(pytest.mark, lane))


# Provider credentials a developer commonly has in .env, and which must not
# change what a test asserts. `load_dotenv` repopulates these from the project
# .env whatever the shell says, so clearing them here is the only reliable way.
_AMBIENT_LLM_CREDENTIALS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AWS_BEDROCK_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "LLM_DEFAULT_PROVIDER",
    "OLLAMA_BASE_URL",
)

# Pinned rather than cleared: this one is a bool the code branches on, and CI
# sets it false for the whole job while a developer's .env commonly sets it
# true. Left inherited, a test asserting LLM behaviour passes in one place and
# fails in the other. "true" matches the schema default (a kill switch, not an
# enable switch); tests exercising the disabled path set it themselves.
_LLM_ENABLED_FOR_TESTS = "true"


@pytest.fixture(autouse=True)
def _no_ambient_llm_credentials(
    request: pytest.Request, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Make LLM behaviour independent of whether the machine has an API key.

    Whether an LLM is available changes real behaviour — which layers run, and
    whether the auth gate fires — so a test that reads ambient credentials
    asserts something different on a laptop with a key than in CI without one.

    That is not hypothetical: a contract test asserting generation returns 401
    passed locally and failed in CI for exactly this reason. It was green
    because the developer had a key, not because the code was right.

    Set to empty rather than deleted, deliberately: `load_dotenv` is called at
    module import, imports happen lazily inside tests, and it repopulates any
    variable that is ABSENT — so deleting them is undone the first time a test
    imports a config module. It leaves a variable that already exists alone,
    even an empty one, and the code treats empty as unset.

    Tests that want a credential set one themselves; monkeypatch runs after this
    fixture, so setting one still works. Tests marked ``llm`` deliberately use a
    real provider and are left alone.
    """
    if request.node.get_closest_marker("llm"):
        return
    for name in _AMBIENT_LLM_CREDENTIALS:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("LLM_ENABLED", _LLM_ENABLED_FOR_TESTS)


@pytest.fixture(autouse=True)
def _block_external_network(request: pytest.Request, monkeypatch: pytest.MonkeyPatch):
    """Block outbound network for contract + integration tests unless opted out.

    Integration tests run the app in-process and must stay hermetic (local
    storage, no live Azure). Guarding them here turns an accidental live-storage
    call into a fast, actionable failure instead of a multi-minute hang that
    trips the pytest timeout. Loopback (localhost) stays allowed, so the
    RUN_LIVE_API_TESTS lane against a local dev server is unaffected. Mark a test
    with @pytest.mark.allow_network to opt out.
    """
    if request.node.get_closest_marker("allow_network"):
        yield
        return
    if not (
        request.node.get_closest_marker("contract")
        or request.node.get_closest_marker("integration")
    ):
        yield
        return

    real_connect = socket.socket.connect
    blocked: list[str] = []

    def guarded_connect(self, address):  # type: ignore[no-untyped-def]
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            blocked.append(str(host))
            # A plain exception, not pytest.fail(). This runs on whatever thread
            # opened the socket, and for an in-process ASGI test that is
            # TestClient's worker thread, mid-request. pytest.fail raises
            # `Failed`, which derives from BaseException, so no `except
            # Exception` in the application catches it — the request produced no
            # response at all and surfaced as a bare 500 with
            # "No response returned", which reads as an application bug.
            #
            # Diagnosing that from the 500 cost hours (#432): the endpoint was
            # fine, the guard was firing. ConnectionError is what a blocked
            # connection actually looks like to the code under test, so the app
            # handles it as it would any network failure, and the assertion
            # below reports what was really blocked.
            raise ConnectionError(
                f"External network access blocked in {request.node.nodeid} "
                f"(connect to {host!r}). Mark with @pytest.mark.allow_network "
                "if intentional."
            )
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    yield
    if blocked:
        pytest.fail(
            f"{request.node.nodeid} reached the network: {sorted(set(blocked))}. "
            "Mark with @pytest.mark.allow_network if intentional, or point the "
            "code under test at a local source."
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not call.excinfo:
        return
    exc = call.excinfo.value
    if exc.__class__.__name__ != "Failed":
        return
    msg = str(exc)
    if "Timeout" not in msg and "timeout" not in msg.lower():
        return
    threads = []
    for thread in threading.enumerate():
        if thread is threading.current_thread():
            continue
        stack = "".join(traceback.format_stack(sys._current_frames()[thread.ident]))
        threads.append(f"Thread {thread.name} (id={thread.ident}):\n{stack}")
    if threads:
        report.longrepr = (
            f"{report.longrepr}\n\nActive threads at timeout:\n" + "\n".join(threads)
        )

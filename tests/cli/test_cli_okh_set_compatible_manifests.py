"""`ohm okh set-compatible-manifests` reads the manifest, changes the list, writes it back (#684).

The command used to fail before it sent anything (its two helpers took a `cli_ctx`
argument nobody passed, and it read a `server_url` the context does not have), so
no test ever reached its requests. These run the real command against a local HTTP
server that stands in for `GET` and `PUT /v1/api/okh/{id}` and records what it gets.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from click.testing import CliRunner

from src.cli.base import CLIConfig, CLIContext
from src.cli.okh import okh_group

KEY = "ohm_test_key_not_a_secret"
MANIFEST_ID = "11111111-1111-1111-1111-111111111111"
A, B, C = "aaaaaaaa-0000-0000-0000-000000000001", "bbbb", "cccc"


@pytest.fixture
def node():
    """A stand-in node holding one manifest. Returns (url, calls, state)."""
    calls = []
    state = {
        "manifest": {
            "title": "Widget",
            "version": "1.0.0",
            "compatible_manifest_ids": [A, B],
            "status": "success",
            "message": "OKH manifest retrieved successfully",
        },
        "get_status": 200,
        "put_status": 200,
        "put_detail": None,
    }

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status, body):
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _record(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else None
            calls.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "json": body,
                }
            )
            return body

        def do_GET(self):
            self._record()
            if state["get_status"] != 200:
                return self._reply(state["get_status"], {"detail": "not found"})
            self._reply(200, state["manifest"])

        def do_PUT(self):
            body = self._record()
            if state["put_status"] != 200:
                return self._reply(state["put_status"], {"detail": state["put_detail"]})
            state["manifest"] = {**state["manifest"], **body}
            self._reply(200, state["manifest"])

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", calls, state
    server.shutdown()


def _run(url, *args):
    config = CLIConfig()
    config.server_url = url
    return CliRunner().invoke(
        okh_group,
        ["set-compatible-manifests", MANIFEST_ID, *args],
        obj=CLIContext(config),
    )


def _written(calls):
    puts = [c for c in calls if c["method"] == "PUT"]
    assert len(puts) == 1, calls
    return puts[0]["json"]["compatible_manifest_ids"]


def test_positional_ids_replace_the_list(node):
    url, calls, _ = node

    result = _run(url, C)

    assert result.exit_code == 0, result.output
    assert _written(calls) == [C]
    assert [c["method"] for c in calls] == ["GET", "PUT"]
    assert all(c["path"] == f"/v1/api/okh/{MANIFEST_ID}" for c in calls)


def test_add_keeps_the_existing_ids_and_appends(node):
    url, calls, _ = node

    result = _run(url, "--add", C)

    assert result.exit_code == 0, result.output
    assert _written(calls) == [A, B, C]


def test_remove_drops_one_id(node):
    url, calls, _ = node

    result = _run(url, "--remove", A)

    assert result.exit_code == 0, result.output
    assert _written(calls) == [B]


def test_clear_empties_the_list(node):
    url, calls, _ = node

    result = _run(url, "--clear")

    assert result.exit_code == 0, result.output
    assert _written(calls) == []


def test_both_requests_carry_the_api_key(node, monkeypatch):
    url, calls, _ = node
    monkeypatch.setenv("OHM_API_KEY", KEY)

    result = _run(url, "--add", C)

    assert result.exit_code == 0, result.output
    assert [c["authorization"] for c in calls] == [f"Bearer {KEY}"] * 2


def test_an_unknown_manifest_is_reported_and_nothing_is_written(node):
    url, calls, state = node
    state["get_status"] = 404

    result = _run(url, "--add", C)

    assert result.exit_code != 0
    assert "not found" in result.output
    assert [c["method"] for c in calls] == ["GET"]


def test_a_refused_write_fails_with_the_nodes_reason(node):
    url, _, state = node
    state.update(put_status=403, put_detail="You do not own this manifest")

    result = _run(url, "--add", C)

    assert result.exit_code != 0
    assert "You do not own this manifest" in result.output

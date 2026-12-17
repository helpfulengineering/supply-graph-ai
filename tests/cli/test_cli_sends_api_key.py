"""The CLI sends OHM_API_KEY to the node it talks to (#664).

Each test runs a real CLI code path against a local HTTP server that records
the headers it receives, so what is asserted is what a node would see.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from click.testing import CliRunner

from src.cli.base import APIClient, CLIConfig, CLIContext
from src.cli.federation import federation_group

KEY = "ohm_test_key_not_a_secret"


@pytest.fixture
def node():
    """A stand-in node: answers every request with `{}` and records its headers."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            received.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                }
            )
            body = json.dumps({}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_DELETE = _answer

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()


@pytest.mark.asyncio
async def test_the_shared_client_sends_the_key(node, monkeypatch):
    url, received = node
    monkeypatch.setenv("OHM_API_KEY", KEY)
    config = CLIConfig()
    config.server_url = url

    await APIClient(config).request("GET", "/api/anything")

    assert received[-1]["authorization"] == f"Bearer {KEY}"


@pytest.mark.asyncio
async def test_nothing_is_sent_when_no_key_is_set(node, monkeypatch):
    url, received = node
    monkeypatch.delenv("OHM_API_KEY", raising=False)
    config = CLIConfig()
    config.server_url = url

    await APIClient(config).request("GET", "/api/anything")

    assert received[-1]["authorization"] is None


def _run(group, args, url):
    config = CLIConfig()
    config.server_url = url
    return CliRunner().invoke(group, args, obj=CLIContext(config))


def test_federation_follow_sends_the_key(node, monkeypatch):
    url, received = node
    monkeypatch.setenv("OHM_API_KEY", KEY)

    _run(federation_group, ["follow", "did:key:zPeer"], url)

    assert received[-1]["path"].endswith("/peers/did:key:zPeer/follow")
    assert received[-1]["authorization"] == f"Bearer {KEY}"


def test_federation_peers_sends_the_key(node, monkeypatch):
    url, received = node
    monkeypatch.setenv("OHM_API_KEY", KEY)

    _run(federation_group, ["peers"], url)

    assert received[-1]["method"] == "GET"
    assert received[-1]["authorization"] == f"Bearer {KEY}"


def test_federation_unfollow_sends_the_key(node, monkeypatch):
    url, received = node
    monkeypatch.setenv("OHM_API_KEY", KEY)

    _run(federation_group, ["follow", "did:key:zPeer", "--unfollow"], url)

    assert received[-1]["method"] == "DELETE"
    assert received[-1]["authorization"] == f"Bearer {KEY}"

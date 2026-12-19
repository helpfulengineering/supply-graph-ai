"""`ohm system health` and `ohm system ping` report on the node you point at (#666)."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from click.testing import CliRunner

from src.cli.main import cli

HEALTH = {"status": "ok", "version": "9.9.9", "domains": ["manufacturing"]}


@pytest.fixture
def closed_url():
    """A URL on this machine with nothing listening."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}"


@pytest.fixture
def node_url():
    """A stand-in node whose /health answers like the real one."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(HEALTH).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _ohm(url, *args):
    return CliRunner().invoke(cli, ["--server-url", url, "system", *args])


def test_health_fails_when_the_node_is_down(closed_url):
    result = _ohm(closed_url, "health")

    assert result.exit_code != 0
    assert "healthy" not in result.output


def test_health_reports_healthy_when_the_node_answers_ok(node_url):
    result = _ohm(node_url, "health")

    assert result.exit_code == 0, result.output
    assert "System is healthy" in result.output


def test_ping_reaches_the_node_at_the_port_in_the_url(node_url):
    result = _ohm(node_url, "ping")

    assert result.exit_code == 0, result.output
    assert "Server is reachable" in result.output


def test_ping_fails_and_names_the_url_port_when_nothing_is_listening(closed_url):
    result = _ohm(closed_url, "ping")

    assert result.exit_code != 0
    assert closed_url.rsplit(":", 1)[1] in result.output


def test_ping_uses_the_default_port_of_the_scheme():
    result = _ohm("https://127.0.0.1", "ping")

    assert result.exit_code != 0
    assert "127.0.0.1:443" in result.output


def test_an_explicit_port_still_overrides_the_url(node_url, closed_url):
    port = node_url.rsplit(":", 1)[1]

    result = _ohm(closed_url, "ping", "--port", port)

    assert result.exit_code == 0, result.output
    assert "Server is reachable" in result.output

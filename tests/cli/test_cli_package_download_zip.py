"""`ohm package download-zip` runs, and talks to the node the way the rest of the CLI does (#683).

The command used to fail before it sent anything (`unexpected keyword argument
'strict_mode'`), so no test ever reached its request. These run the real command
against a local HTTP server that records what it receives.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from click.testing import CliRunner

from src.cli.base import CLIConfig, CLIContext
from src.cli.package import package_group

KEY = "ohm_test_key_not_a_secret"
ZIP_BYTES = b"PK\x03\x04 pretend zip archive"


@pytest.fixture
def node():
    """A stand-in node. `answer` is set per test: (status, content_type, body)."""
    received = []
    answer = {"status": 200, "type": "application/zip", "body": ZIP_BYTES}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            received.append(
                {
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "json": json.loads(self.rfile.read(length) or b"null"),
                }
            )
            self.send_response(answer["status"])
            self.send_header("Content-Type", answer["type"])
            self.send_header("Content-Length", str(len(answer["body"])))
            self.end_headers()
            self.wfile.write(answer["body"])

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received, answer
    server.shutdown()


def _download(url, *args):
    config = CLIConfig()
    config.server_url = url
    return CliRunner().invoke(
        package_group, ["download-zip", *args], obj=CLIContext(config)
    )


def test_it_downloads_the_requested_packages_into_a_zip(node, tmp_path):
    url, received, _ = node
    out = tmp_path / "packages.zip"

    result = _download(
        url, "community/widget@1.0.0", "acme/bracket@2.1.0", "-o", str(out)
    )

    assert result.exit_code == 0, result.output
    assert out.read_bytes() == ZIP_BYTES
    assert received[-1]["path"] == "/v1/api/package/download-zip"
    assert received[-1]["json"] == {
        "items": [
            {"org": "community", "project": "widget", "version": "1.0.0"},
            {"org": "acme", "project": "bracket", "version": "2.1.0"},
        ]
    }


def test_it_sends_the_api_key(node, tmp_path, monkeypatch):
    url, received, _ = node
    monkeypatch.setenv("OHM_API_KEY", KEY)

    result = _download(url, "community/widget@1.0.0", "-o", str(tmp_path / "p.zip"))

    assert result.exit_code == 0, result.output
    assert received[-1]["authorization"] == f"Bearer {KEY}"


def test_a_refusal_from_the_node_fails_with_its_reason_and_writes_nothing(
    node, tmp_path
):
    url, _, answer = node
    answer.update(
        status=404,
        type="application/json",
        body=json.dumps({"detail": "Package acme/bracket@2.1.0 not found"}).encode(),
    )
    out = tmp_path / "packages.zip"

    result = _download(url, "acme/bracket@2.1.0", "-o", str(out))

    assert result.exit_code != 0
    assert "acme/bracket@2.1.0 not found" in result.output
    assert not out.exists()


def test_a_malformed_spec_is_refused_before_any_request(node, tmp_path):
    url, received, _ = node

    result = _download(url, "no-version-here", "-o", str(tmp_path / "p.zip"))

    assert result.exit_code != 0
    assert "expected org/project@version" in result.output
    assert received == []

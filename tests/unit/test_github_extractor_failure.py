"""A GitHub import that can't read the repository must fail, not invent one (#663).

``extract_project`` used to answer any API failure with a made-up project: a
placeholder description, an MIT licence, a "Mock Project" README and a LICENSE
file, and it recorded the run as a success.  Nothing downstream could tell the
data was invented, so a manifest generated from it carried a licence the
repository never declared.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import AsyncMock, patch

import pytest

from src.core.generation.platforms.github import GitHubExtractor

URL = "https://github.com/acme/widget"


@pytest.fixture
def extractor(tmp_path):
    return GitHubExtractor(cache_dir=str(tmp_path), github_token="unused")


@pytest.mark.asyncio
async def test_an_api_failure_raises_with_the_real_reason(extractor):
    boom = RuntimeError("403 rate limit exceeded")
    with patch.object(extractor, "_cached_api_request", AsyncMock(side_effect=boom)):
        with pytest.raises(RuntimeError, match="403 rate limit exceeded"):
            await extractor.extract_project(URL)


@pytest.fixture
def github():
    """A stand-in GitHub API that answers every request with the status it's told."""
    state = {"status": 404, "headers": {}}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(state["status"])
            for name, value in state["headers"].items():
                self.send_header(name, value)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    "status, headers, says",
    [
        (403, {"X-RateLimit-Remaining": "0"}, "rate limit"),
        (404, {}, "not found"),
        (401, {}, "token"),
    ],
)
@pytest.mark.asyncio
async def test_a_refused_lookup_says_why_and_names_the_repository(
    extractor, github, status, headers, says
):
    github.update(status=status, headers=headers)
    extractor.base_url = github["url"]
    with pytest.raises(ValueError) as failure:
        await extractor.extract_project(URL)
    message = str(failure.value)
    assert "acme/widget" in message
    assert says in message.lower()


@pytest.mark.asyncio
async def test_a_failed_extraction_is_recorded_as_a_failure(extractor):
    with patch.object(
        extractor, "_cached_api_request", AsyncMock(side_effect=RuntimeError("down"))
    ):
        with pytest.raises(RuntimeError):
            await extractor.extract_project(URL)
    assert extractor.metrics.success is False


@pytest.mark.asyncio
async def test_an_invalid_url_is_refused_as_such(extractor):
    with pytest.raises(ValueError, match="Invalid GitHub URL"):
        await extractor.extract_project("https://example.com/not/github")

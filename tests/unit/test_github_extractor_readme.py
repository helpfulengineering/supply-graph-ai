"""GitHubExtractor must actually read the README it fetched.

``extract_project`` imported ``base64`` locally further down the function
(for the LICENSE and BOM branches).  A local import makes the name local to the
*whole* function, so the earlier README decode raised ``UnboundLocalError`` --
which the bare ``except: pass`` around it swallowed.  The README of every
GitHub-sourced generation was therefore silently dropped.  ruff 0.17's F823
is what finally surfaced it.
"""

import base64
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.generation.platforms.github import GitHubExtractor

README_TEXT = "# Real Project\n\nBuild instructions that came from the API."


def _b64(text: str) -> dict:
    return {"content": base64.b64encode(text.encode()).decode()}


@pytest.mark.asyncio
async def test_readme_fetched_from_the_api_reaches_the_extracted_project(tmp_path):
    async def fake_api(client, url, cache_key):
        if cache_key.startswith("repo_"):
            return {"name": "widget", "full_name": "acme/widget"}
        if cache_key.startswith("readme_"):
            return _b64(README_TEXT)
        return None  # contents, releases, LICENSE and BOM lookups: nothing there

    docs_listing = MagicMock(status_code=404)  # the extra docs/ probe

    extractor = GitHubExtractor(cache_dir=str(tmp_path), github_token="unused")
    with (
        patch.object(extractor, "_cached_api_request", side_effect=fake_api),
        patch.object(
            extractor, "_scan_directories_recursively", AsyncMock(return_value=[])
        ),
        patch("httpx.AsyncClient.get", AsyncMock(return_value=docs_listing)),
    ):
        project = await extractor.extract_project("https://github.com/acme/widget")

    assert (
        not project.metadata.get("description") == "Mock repository description"
    ), "extraction fell back to mock data; the real code path never ran"
    assert project.raw_content.get("README.md") == README_TEXT
    assert any(
        f.path == "README.md" and f.content == README_TEXT for f in project.files
    )

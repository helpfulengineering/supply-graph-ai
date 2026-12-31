"""Which pull requests prove that people can still join and sign in.

A path filter goes stale in silence: rename a file it names and the suite stops
running for it, with nothing red. So the files are checked as well as the filter.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[2]


def _jobs(name: str) -> dict:
    path = _ROOT / ".github" / "workflows" / name
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]


def _accounts_pattern() -> str:
    script = "\n".join(
        str(step.get("run", "")) for step in _jobs("ci-cd.yml")["changes"]["steps"]
    )
    found = re.search(r"accounts_pattern='([^']+)'", script)
    assert found, "ci-cd.yml no longer sets accounts_pattern"
    return found.group(1)


def test_the_new_visitor_check_reports_on_every_pull_request():
    """A required check that can be skipped is not a check."""
    job = _jobs("ci-cd.yml")["new-visitor"]
    assert "if" not in job
    assert "@new-visitor" in str(job["steps"])


def test_the_suites_get_the_settings_the_cli_needs():
    """The membership suite runs `ohm`, which refuses to start in production
    without the encryption settings. A developer's own .env hides that."""
    steps = _jobs("ci-cd.yml")["new-visitor"]["steps"]
    script = next(s["run"] for s in steps if s.get("name") == "Start a throwaway node")
    names, loop = re.search(
        r"for name in ([^;]+); do\n(.*?)\ndone", script, re.S
    ).groups()
    assert {"API_KEYS", "OHM_ENCRYPTION_SALT", "OHM_ENCRYPTION_PASSWORD"} <= set(
        names.split()
    )
    assert '"$name=$value" >> "$GITHUB_ENV"' in loop


@pytest.mark.parametrize(
    "path",
    [
        "src/core/auth/registration.py",
        "src/core/api/routes/identity.py",
        "src/core/api/models/identity/policy.py",
        "src/core/api/account_attempts.py",
        "src/core/api/dependencies.py",
        "src/core/api/middleware.py",
        "src/core/services/auth_service.py",
        "src/core/storage/auth_storage.py",
        "src/core/storage/identity_key_store.py",
        "src/cli/identity.py",
        "frontend/src/features/auth/LoginView.tsx",
        "frontend/src/features/settings/InvitesPanel.tsx",
        "frontend/src/context/AuthContext.tsx",
        "frontend/src/queryClient.ts",
        "frontend/src/api/ohm/identity.ts",
        "frontend/src/components/layout/SessionControl.tsx",
        "frontend/src/components/layout/SiteHeader.tsx",
        "frontend/app/register/page.tsx",
        "frontend/e2e/uat/people.ts",
    ],
)
def test_a_change_to_sign_in_or_accounts_runs_the_membership_suite(path):
    assert (_ROOT / path).is_file(), f"{path} moved: update accounts_pattern"
    assert re.search(_accounts_pattern(), path)


@pytest.mark.parametrize(
    "path", ["src/core/api/routes/okh.py", "frontend/src/features/match/x.tsx"]
)
def test_other_changes_do_not_wait_for_it(path):
    assert not re.search(_accounts_pattern(), path)


def test_the_live_site_is_checked_only_after_both_halves_are_deployed():
    job = _jobs("release.yml")["verify-live-entrances"]
    assert set(job["needs"]) == {"deploy-azure", "deploy-frontend-azure"}
    # With no `if:`, a run that did not deploy skips it.
    assert "if" not in job

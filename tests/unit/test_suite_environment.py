"""Canary: the test suite must run in a relaxed environment, on any machine.

Whether the app treats itself as a real deployment decides whether it enforces
auth, applies rate limits, and refuses default encryption (see
``src.config.schema.is_production_like``). Most of the suite assumes it does not.

CI pins ``ENVIRONMENT: test`` in the workflow. A developer machine has no such
pin: ``ENVIRONMENT`` comes from their shell or, because the app calls
``load_dotenv()`` at import, from a project ``.env`` written for a real
deployment. An unset or unrecognised name is production-like by design (it fails
closed), so the same ``make ready`` that passes in CI produced 88 failures about
401s and 429s on a laptop — failures that name nothing about their cause.

``tests/conftest.py`` defaults ``ENVIRONMENT`` to ``test`` before the app is
imported. This test is what makes that default impossible to lose quietly, and
turns the one remaining way to defeat it — an explicit ``ENVIRONMENT=production``
in the shell — into a single readable failure.
"""

from __future__ import annotations

import pytest

from src.config import settings
from src.config.schema import is_production_like

pytestmark = pytest.mark.unit


def test_the_suite_runs_in_a_relaxed_environment():
    assert not is_production_like(settings.ENVIRONMENT), (
        f"The suite resolved ENVIRONMENT={settings.ENVIRONMENT!r}, which the app "
        "treats as a real deployment: auth is enforced, rate limits apply and "
        "default encryption is refused, so unrelated tests fail with 401 and 429.\n"
        "    tests/conftest.py defaults ENVIRONMENT to 'test' before the app "
        "imports, so something set it explicitly — a shell export or "
        "`env ENVIRONMENT=...`.\n"
        "    -> unset it, or use ENVIRONMENT=test / development."
    )

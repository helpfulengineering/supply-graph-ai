"""People using the website get their own limits (#746).

On the hosted node the website calls the API over a public address shared with
other customers, so the API cannot trust it by address. It proves itself with a
secret, and only then is the visitor's address believed.
"""

import logging

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from src.core.api.middleware import (
    SENSITIVE_PATH_LIMITS,
    RateLimitingMiddleware,
    WebsiteVisitorMiddleware,
    setup_api_middleware,
)

SECRET = "a-secret-only-the-website-and-api-hold"
WEBSITE = "20.51.0.9"
LOGIN = "/v1/api/identity/login"


def _client(monkeypatch, secret: str = SECRET) -> TestClient:
    monkeypatch.setenv("OHM_PROXY_SECRET", secret)
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    app = FastAPI()
    app.add_middleware(RateLimitingMiddleware, requests_per_minute=100)
    app.add_middleware(WebsiteVisitorMiddleware)

    @app.get("/seen")
    async def seen(request: Request):
        return {"client": request.client.host, "headers": dict(request.headers)}

    @app.post(LOGIN)
    async def login():
        return {"ok": True}

    return TestClient(app, client=(WEBSITE, 443))


def _from_website(forwarded_for: str, secret: str = SECRET) -> dict:
    return {"X-OHM-Forwarded-For": forwarded_for, "X-OHM-Proxy-Secret": secret}


def test_two_website_visitors_do_not_share_a_sign_in_limit(monkeypatch):
    client = _client(monkeypatch)
    limit = SENSITIVE_PATH_LIMITS[LOGIN]
    first, second = _from_website("203.0.113.1"), _from_website("203.0.113.2")

    codes = [client.post(LOGIN, headers=first).status_code for _ in range(limit + 1)]

    assert codes == [200] * limit + [429]
    assert client.post(LOGIN, headers=second).status_code == 200


@pytest.mark.parametrize(
    "forwarded_for",
    [
        "203.0.113.42",
        # The visitor wrote the first entry; the website's ingress added the last.
        "198.51.100.7, 203.0.113.42",
        # A second proxy in front of the website, on a private address.
        "198.51.100.7, 203.0.113.42, 10.0.0.4",
    ],
)
def test_the_visitor_is_the_address_the_websites_own_proxy_saw(
    monkeypatch, forwarded_for
):
    client = _client(monkeypatch)
    seen = client.get("/seen", headers=_from_website(forwarded_for)).json()
    assert seen["client"] == "203.0.113.42"


@pytest.mark.parametrize("node_secret", [SECRET, "", "   "])
@pytest.mark.parametrize("sent", ["wrong", "", "   ", None])
def test_without_the_right_secret_the_address_is_not_believed(
    monkeypatch, node_secret, sent
):
    """Including the trap where a node with no secret accepts an empty one."""
    client = _client(monkeypatch, node_secret)
    headers = {"X-OHM-Forwarded-For": "203.0.113.42"}
    if sent is not None:
        headers["X-OHM-Proxy-Secret"] = sent
    assert client.get("/seen", headers=headers).json()["client"] == WEBSITE


@pytest.mark.parametrize("sent", [SECRET, "wrong-secret"])
def test_the_secret_goes_no_further_and_is_not_logged(monkeypatch, caplog, sent):
    client = _client(monkeypatch)
    with caplog.at_level(logging.DEBUG):
        seen = client.get("/seen", headers=_from_website("203.0.113.42", sent)).json()
    assert "x-ohm-proxy-secret" not in seen["headers"]
    assert sent not in caplog.text


def test_a_mismatch_is_reported_once(monkeypatch, caplog):
    """Otherwise a typo in one of the two settings looks like nothing at all."""
    client = _client(monkeypatch)
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            client.get("/seen", headers=_from_website("203.0.113.42", "wrong"))
    assert caplog.text.count("OHM_PROXY_SECRET") == 1


def test_the_app_logs_the_visitor_and_not_the_website(monkeypatch, caplog):
    """The real stack, in its real order: the request log has to run inside."""
    monkeypatch.setenv("OHM_PROXY_SECRET", SECRET)
    app = FastAPI()
    setup_api_middleware(app)

    with caplog.at_level(logging.INFO):
        TestClient(app, client=(WEBSITE, 443)).get(
            "/", headers=_from_website("203.0.113.42")
        )

    started = [r for r in caplog.records if "Request started" in r.message]
    assert [r.client_ip for r in started] == ["203.0.113.42"]

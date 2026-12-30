"""What reaches an operator's log, checked as text."""

import io
import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.config import settings
from src.core.api.middleware import RateLimitingMiddleware, RequestTrackingMiddleware
from src.core.storage.constants import AUTH_USERNAME_INDEX_PREFIX
from src.core.utils.logging import StructuredLogFormatter, setup_logging


def _written(message="hello", args=(), **fields):
    record = logging.makeLogRecord(
        {"msg": message, "args": args, "levelno": logging.INFO, **fields}
    )
    return json.loads(StructuredLogFormatter().format(record))


def test_the_fields_an_operator_needs_are_written():
    fields = {
        "status_code": 409,
        "client_ip": "203.0.113.9",
        "processing_time": 0.25,
        "path": "/x",
        "request_id": "r",
        "reason": "username_taken",
    }
    assert fields.items() <= _written(**fields).items()


def test_a_field_nobody_allowed_is_not_written():
    line = _written(password="secret", errors=[{"input": "secret"}], extra={"a": 1})
    assert "secret" not in json.dumps(line)
    assert "a" not in line


def test_a_shielded_node_leaves_out_the_client_address(monkeypatch):
    monkeypatch.setattr(settings, "OHM_SECURITY_MODE", "shielded")
    line = _written(client_ip="203.0.113.9", path="/x")
    assert "client_ip" not in line
    assert line["path"] == "/x"


def test_a_username_in_a_storage_error_is_removed():
    key = f"{AUTH_USERNAME_INDEX_PREFIX}/ada.lovelace.json"
    text = json.dumps(_written("Failed to store object %s: timeout", (key,)))
    assert "ada" not in text
    assert "timeout" in text


@pytest.fixture
def root_logger():
    root, access = logging.getLogger(), logging.getLogger("uvicorn.access")
    before = root.handlers[:], root.level, access.filters[:]
    yield
    root.handlers[:], root.level, access.filters[:] = before


def test_an_error_is_written_once(root_logger, capsys):
    setup_logging()
    logging.getLogger("a").error("broken")
    logging.getLogger("a").info("fine")
    out, err = capsys.readouterr()
    assert "broken" in err and "broken" not in out
    assert "fine" in out and "fine" not in err


@pytest.mark.parametrize("mode, shown", [("peacetime", True), ("shielded", False)])
def test_the_web_servers_own_line_follows_the_mode(
    root_logger, monkeypatch, mode, shown
):
    setup_logging()
    monkeypatch.setattr(settings, "OHM_SECURITY_MODE", mode)
    stream = io.StringIO()
    access = logging.getLogger("uvicorn.access")
    monkeypatch.setattr(access, "handlers", [logging.StreamHandler(stream)])
    monkeypatch.setattr(access, "level", logging.INFO)
    monkeypatch.setattr(access, "disabled", False)
    access.info(
        '%s - "%s %s HTTP/%s" %d', "203.0.113.9:5", "GET", "/health", "1.1", 200
    )
    assert ("203.0.113.9" in stream.getvalue()) is shown
    assert '"GET /health HTTP/1.1" 200' in stream.getvalue()


def test_too_many_attempts_from_one_address_say_so(caplog):
    """The per-address limit answers before the route does."""
    app = FastAPI()
    app.add_middleware(RateLimitingMiddleware)
    app.add_middleware(RequestTrackingMiddleware)

    @app.post("/v1/api/identity/login")
    def login():
        return {}

    client = TestClient(app)
    with caplog.at_level(logging.INFO):
        answers = [client.post("/v1/api/identity/login") for _ in range(6)]

    assert [a.status_code for a in answers] == [200] * 5 + [429]
    assert answers[-1].json()["reason"] == "rate_limited"
    lines = [json.loads(StructuredLogFormatter().format(r)) for r in caplog.records]
    attempts = [line for line in lines if "outcome" in line]
    assert len(attempts) == 6
    assert (attempts[-1]["outcome"], attempts[-1]["reason"]) == (
        "refused",
        "rate_limited",
    )

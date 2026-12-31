"""CLI wiring tests for the identity group (Slice 1)."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import httpx
import pytest
from click.testing import CliRunner

from src.cli.base import CLIConfig, CLIContext
from src.cli.identity import identity_group


def test_registration_set_sends_the_operators_choice(monkeypatch):
    runner = CliRunner()
    seen = {}

    async def fake(cli_ctx, method, path, json=None):
        seen["method"] = method
        seen["path"] = path
        seen["json"] = json
        return {"registration": json["registration"]}

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = runner.invoke(
        identity_group,
        ["registration", "--set", "closed"],
        obj=CLIContext(CLIConfig()),
    )
    assert result.exit_code == 0, result.output
    assert seen == {
        "method": "PUT",
        "path": "/registration",
        "json": {"registration": "closed"},
    }
    assert "closed" in result.output


def test_creating_a_key_shows_when_it_expires(monkeypatch):
    for expires_at, shown in (("2027-06-26T09:30:00", "2027-06-26"), (None, "never")):

        async def fake(cli_ctx, method, path, json=None):
            return {"key_id": "k", "token": "t", "expires_at": expires_at}

        monkeypatch.setattr("src.cli.identity._request", fake)
        result = CliRunner().invoke(
            identity_group,
            ["keys", "create", "--name", "ci"],
            obj=CLIContext(CLIConfig()),
        )
        assert f"Expires: {shown}" in result.output


def test_invite_mint_sends_the_expiry_and_use_limit(monkeypatch):
    runner = CliRunner()
    seen = {}

    async def fake(cli_ctx, method, path, json=None):
        seen["method"] = method
        seen["path"] = path
        seen["json"] = json
        return {
            "invite_id": "11111111-1111-4111-8111-111111111111",
            "token": "minted-token",
            "expires_at": "2026-12-01T00:00:00Z",
            "use_limit": 4,
        }

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = runner.invoke(
        identity_group,
        ["invite", "mint", "--ttl-days", "7", "--use-limit", "4"],
        obj=CLIContext(CLIConfig()),
    )
    assert result.exit_code == 0, result.output
    assert seen == {
        "method": "POST",
        "path": "/invites",
        "json": {"ttl_days": 7, "use_limit": 4},
    }
    assert "minted-token" in result.output


def test_coordinate_sends_the_subject_and_shows_expiry(monkeypatch):
    runner = CliRunner()
    seen = {}

    async def fake(cli_ctx, method, path, json=None):
        seen["method"] = method
        seen["path"] = path
        seen["json"] = json
        return {
            "grant_id": "11111111-1111-4111-8111-111111111111",
            "expires_at": "2027-05-02T00:00:00Z",
            "permissions": ["coordinate"],
        }

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = runner.invoke(
        identity_group,
        ["coordinate", "did:key:z6MkAda"],
        obj=CLIContext(CLIConfig()),
    )
    assert result.exit_code == 0, result.output
    assert seen == {
        "method": "POST",
        "path": "/coordinate",
        "json": {"subject_did": "did:key:z6MkAda"},
    }
    assert "2027-05-02T00:00:00Z" in result.output


def test_recover_passes_on_why_the_node_refused(monkeypatch):
    refusal = "Recovery codes are turned off on this node. To get back in, contact Ada."

    async def fake(*args, **kwargs):
        request = httpx.Request("POST", "http://node/v1/api/identity/recover")
        response = httpx.Response(403, json={"detail": refusal}, request=request)
        response.raise_for_status()

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = CliRunner().invoke(
        identity_group, ["recover", "--code", "x"], obj=CLIContext(CLIConfig())
    )
    assert refusal in result.output


def _change_password(monkeypatch, answer, typed="old one\nnew one\nnew one\n"):
    sent = []

    async def fake(cli_ctx, method, path, json=None):
        sent.append((method, path, json))
        request = httpx.Request("POST", "http://node/v1/api/identity/password")
        response = httpx.Response(answer[0], json=answer[1], request=request)
        response.raise_for_status()
        return response.json()

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = CliRunner().invoke(
        identity_group, ["password"], input=typed, obj=CLIContext(CLIConfig())
    )
    return result, sent


def test_password_asks_for_both_and_shows_neither(monkeypatch):
    result, sent = _change_password(
        monkeypatch, (200, {"message": "Password changed."})
    )
    assert result.exit_code == 0, result.output
    assert sent == [
        (
            "POST",
            "/password",
            {"current_password": "old one", "new_password": "new one"},
        )
    ]
    assert "Password changed." in result.output
    assert "old one" not in result.output and "new one" not in result.output


def test_a_mistyped_new_password_is_asked_for_again(monkeypatch):
    typed = "old one\nnew one\nnew two\nnew one\nnew one\n"
    _result, sent = _change_password(monkeypatch, (200, {"message": "ok"}), typed)
    assert sent[0][2]["new_password"] == "new one"


@pytest.mark.parametrize(
    "status, detail, shown",
    [
        (403, "That is not your current password.", "not your current password"),
        (422, "Many people use that password.", "Many people use"),
        (429, "Too many attempts.", "Too many attempts"),
        (401, "Missing authentication token.", "key from your own account page"),
    ],
)
def test_password_passes_on_why_the_node_refused(monkeypatch, status, detail, shown):
    result, _ = _change_password(monkeypatch, (status, {"detail": detail}))
    assert result.exit_code == 1
    assert shown in result.output


def test_identity_group_exposes_subcommands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["--help"])
    assert result.exit_code == 0
    for cmd in (
        "whoami",
        "password",
        "keys",
        "accounts",
        "identities",
        "grants",
        "spaces",
        "attestations",
        "reputation",
        "bindings",
        "directory",
        "security-policy",
        "registration",
        "invite",
    ):
        assert cmd in result.output


def test_spaces_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["spaces", "--help"])
    assert result.exit_code == 0
    for cmd in ("claim", "show", "list"):
        assert cmd in result.output


def test_attestations_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["attestations", "--help"])
    assert result.exit_code == 0
    for cmd in ("issue", "certify", "list"):
        assert cmd in result.output


def test_bindings_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["bindings", "--help"])
    assert result.exit_code == 0
    for cmd in ("domain-start", "domain-verify", "oauth", "list"):
        assert cmd in result.output


def test_directory_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["directory", "--help"])
    assert result.exit_code == 0
    for cmd in ("publish", "list"):
        assert cmd in result.output


def test_grants_bootstrap_edge_command():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["grants", "--help"])
    assert result.exit_code == 0
    assert "bootstrap-edge" in result.output


def test_identities_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["identities", "--help"])
    assert result.exit_code == 0
    for cmd in ("create", "show", "rotate"):
        assert cmd in result.output


def test_grants_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["grants", "--help"])
    assert result.exit_code == 0
    for cmd in ("issue", "list", "revoke"):
        assert cmd in result.output


def test_keys_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["keys", "--help"])
    assert result.exit_code == 0
    for cmd in ("create", "list", "revoke"):
        assert cmd in result.output


def test_accounts_subgroup_commands():
    runner = CliRunner()
    result = runner.invoke(identity_group, ["accounts", "--help"])
    assert result.exit_code == 0
    for cmd in ("create", "list", "disable", "make-admin", "remove-admin"):
        assert cmd in result.output


def test_accounts_list_can_show_only_the_unused_ones(monkeypatch):
    asked = []

    async def fake(cli_ctx, method, path, json=None):
        asked.append(path)
        return []

    monkeypatch.setattr("src.cli.identity._request", fake)
    for args in (["accounts", "list"], ["accounts", "list", "--unused"]):
        result = CliRunner().invoke(
            identity_group, args, obj=CLIContext(CLIConfig()), catch_exceptions=False
        )
        assert result.exit_code == 0
    assert asked == ["/accounts", "/accounts?unused=true"]


def test_accounts_can_be_made_admins_and_are_listed_as_such(monkeypatch):
    asked = []

    async def fake(cli_ctx, method, path, json=None):
        asked.append((method, path))
        row = {"id": "a1", "display_name": "Ada", "kind": "person", "admin": True}
        return [row] if method == "GET" else row

    monkeypatch.setattr("src.cli.identity._request", fake)
    outputs = [
        CliRunner()
        .invoke(
            identity_group, args, obj=CLIContext(CLIConfig()), catch_exceptions=False
        )
        .output
        for args in (
            ["accounts", "make-admin", "a1"],
            ["accounts", "remove-admin", "a1"],
            ["accounts", "list"],
        )
    ]
    assert asked == [
        ("PUT", "/accounts/a1/admin"),
        ("DELETE", "/accounts/a1/admin"),
        ("GET", "/accounts"),
    ]
    assert "a1 is an admin" in outputs[0]
    assert "a1 is no longer an admin" in outputs[1]
    assert "[active, admin]" in outputs[2]


def test_setup_links_are_created_listed_and_revoked(monkeypatch):
    asked = []

    async def fake(cli_ctx, method, path, json=None):
        asked.append((method, path, json))
        row = {
            "account_id": "a1",
            "display_name": "Ada",
            "kind": "setup",
            "status": "waiting",
            "admin": False,
            "token": "a1.secret",
            "expires_at": "2027-01-09T00:00:00",
        }
        return [row] if method == "GET" else row

    monkeypatch.setattr("src.cli.identity._request", fake)

    def run(*args):
        obj = CLIContext(CLIConfig())
        return CliRunner().invoke(identity_group, ["setup-link", *args], obj=obj)

    made = run("create", "--name", "Ada")
    assert "/setup#a1.secret" in made.output and "2027-01-09" in made.output
    run("create", "--account-id", "a1", "--ttl-days", "3")
    assert "open it yourself" in run("create", "--admin").output
    assert "a1  Ada  [waiting]" in run("list").output
    run("revoke", "a1")
    assert asked == [
        ("POST", "/setup-links", {"display_name": "Ada"}),
        ("POST", "/setup-links", {"account_id": "a1", "ttl_days": 3}),
        ("POST", "/setup-links", {"first_admin": True}),
        ("GET", "/setup-links", None),
        ("POST", "/setup-links/a1/revoke", None),
    ]
    for args in ([], ["--name", "Ada", "--admin"]):
        assert "one of --name, --account-id or --admin" in run("create", *args).output


def test_scripts_are_added_listed_and_given_a_new_key(monkeypatch):
    asked = []
    script = {
        "id": "s1",
        "name": "importer",
        "access": "write",
        "disabled": False,
        "key_expires_at": "2027-06-26T09:30:00",
    }

    async def fake(cli_ctx, method, path, json=None):
        asked.append((method, path, json))
        if method == "GET":
            return [script, {**script, "id": "s2", "key_expires_at": None}]
        return {**script, "token": "secret"}

    monkeypatch.setattr("src.cli.identity._request", fake)

    def run(*args):
        obj = CLIContext(CLIConfig())
        result = CliRunner().invoke(identity_group, ["scripts", *args], obj=obj)
        assert result.exit_code == 0, result.output
        return result.output

    added = run("add", "--name", "importer", "--access", "write", "--days", "30")
    replaced = run("replace-key", "s1")
    for output in (added, replaced):
        assert "secret" in output and "2027-06-26" in output
    listed = run("list")
    assert "s1  importer  [write]  expires=2027-06-26" in listed
    assert "s2  importer  [write]  expires=no working key" in listed
    assert "Disabled importer" in run("disable", "s1")
    assert '"token": "secret"' in run("replace-key", "s1", "--json")
    body = {"name": "importer", "access": "write", "days": 30}
    assert asked[:4] == [
        ("POST", "/scripts", body),
        ("POST", "/scripts/s1/replace-key", {"days": None}),
        ("GET", "/scripts", None),
        ("POST", "/scripts/s1/disable", None),
    ]


def test_a_refused_value_is_explained(monkeypatch):
    limit = "On this node a key can last at most 180 days"
    transport = httpx.MockTransport(
        lambda _: httpx.Response(422, json={"detail": limit})
    )
    real = httpx.AsyncClient
    monkeypatch.setattr(
        "src.cli.identity.httpx.AsyncClient",
        lambda **kwargs: real(**{**kwargs, "transport": transport}),
    )
    result = CliRunner().invoke(
        identity_group,
        ["scripts", "add", "--name", "x", "--days", "999"],
        obj=CLIContext(CLIConfig()),
    )
    assert result.exit_code != 0
    assert limit in result.output


def test_the_key_list_names_the_owner(monkeypatch):
    async def fake(*_, **__):
        key = {"key_id": "k", "name": "laptop", "permissions": ["read"]}
        return [
            {**key, "owner": {"id": "a1", "name": "Ada"}},
            {**key, "owner": {"id": "a2", "name": None}},
            {**key, "owner": None},
        ]

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = CliRunner().invoke(
        identity_group, ["keys", "list"], obj=CLIContext(CLIConfig())
    )
    lines = result.output.splitlines()[-3:]
    assert [line.split("read")[1].strip() for line in lines] == ["Ada", "a2", ""]


def test_accounts_that_lost_an_admin_grant_are_marked(monkeypatch):
    async def fake(*_, **__):
        return [{"id": "a1", "kind": "person", "lost_admin_did": "did:key:zAda"}]

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = CliRunner().invoke(
        identity_group, ["accounts", "list"], obj=CLIContext(CLIConfig())
    )
    assert "[active, admin grant no longer works: did:key:zAda]" in result.output


def test_signup_stats_shows_the_bad_days_and_why(monkeypatch):
    nothing = {"opened": 0, "succeeded": 0, "refused": 0, "failed": 0, "reasons": {}}
    reasons = {"server_fault": 1, "invite_expired": 3}
    bad = {**nothing, "opened": 7, "refused": 3, "failed": 1, "reasons": reasons}
    days = [
        {
            "date": "2027-03-31",
            "sign_up": bad,
            "sign_in": nothing,
            "recovery": nothing,
            "nobody_joined": True,
            "server_fault": True,
        }
    ]

    async def fake(cli_ctx, method, path, json=None):
        assert (method, path) == ("GET", "/signup-stats")
        return days

    monkeypatch.setattr("src.cli.identity._request", fake)

    def run():
        return CliRunner().invoke(
            identity_group,
            ["signup-stats"],
            obj=CLIContext(CLIConfig()),
            catch_exceptions=False,
        )

    assert run().output.splitlines()[-4:] == [
        "2027-03-31  ! people tried to join and none could, and the node broke",
        "  sign-up: 7 opened, 3 refused, 1 failed",
        "    3 invite_expired",
        "    1 server_fault",
    ]
    days.clear()
    assert "Nobody has tried" in run().output


def test_a_refused_disable_says_why(monkeypatch):
    def refuse(request):
        return httpx.Response(
            409, json={"detail": "The root account cannot be disabled"}
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        "src.cli.identity.httpx.AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(refuse), **kw),
    )
    result = CliRunner().invoke(
        identity_group, ["accounts", "disable", "x"], obj=CLIContext(CLIConfig())
    )
    assert result.exit_code == 1
    assert "The root account cannot be disabled" in result.output


def test_a_refused_registration_shows_the_nodes_own_reason(monkeypatch):
    reason = "This node is closed to new sign-ups. To ask about joining, contact Mitra."

    async def fake(cli_ctx, method, path, json=None):
        response = httpx.Response(403, json={"detail": reason})
        raise httpx.HTTPStatusError(
            "403", request=httpx.Request(method, "http://node"), response=response
        )

    monkeypatch.setattr("src.cli.identity._request", fake)
    result = CliRunner().invoke(
        identity_group,
        ["register", "--display-name", "Ada"],
        obj=CLIContext(CLIConfig()),
    )
    assert reason in result.output

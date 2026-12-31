"""The published guides describe the membership push (#638).

The issues in that push do not each edit the guides. This pass does, once.
A page that slips back to "registration is the security mode" fails here.
"""

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def _read(*parts: str) -> str:
    text = (_ROOT.joinpath(*parts)).read_text(encoding="utf-8")
    return " ".join(text.split())


def test_join_a_node_describes_open_invite_and_closed():
    join = _read("docs-site", "docs", "guides", "join-a-node.md")
    assert "`open`" in join
    assert "`invite`" in join
    assert "`closed`" in join
    assert "overrides" in join
    assert "peacetime" in join and "shielded" in join
    assert "/register?invite=" in join
    assert "expires" in join
    assert "revoked" in join
    assert "open registration is on in" not in join


def test_guides_that_need_an_account_link_to_the_page_that_explains_it():
    """One page says which credential you need. The others do not repeat it."""
    for name in ("join-a-node.md", "get-a-write-key.md", "for-designers.md"):
        page = _read("docs-site", "docs", "guides", name)
        assert "signing-in-accounts-and-keys.md" in page, name


def test_an_operator_can_read_how_to_set_registration_and_mint_invites():
    page = _read("docs-site", "docs", "guides", "manage-people.md")
    assert "ohm identity registration --set" in page
    assert "ohm identity invite mint" in page
    assert "ohm identity invite list" in page
    assert "ohm identity invite revoke" in page
    assert "People → Invites" in page


def test_a_coordinator_reaches_invites_and_the_member_inventory():
    page = _read("docs-site", "docs", "guides", "manage-people.md")
    assert "ohm identity coordinate" in page
    assert "180 days in every" in page
    assert "People → Members" in page
    assert "does not read a private record" in page
    assert "who may register" in page


def test_the_guides_describe_organisation_publishing_and_curated_lists():
    design = _read("docs-site", "docs", "guides", "add-a-design.md")
    org = _read("docs-site", "docs", "guides", "publish-for-an-organisation.md")
    node = _read("docs-site", "docs", "guides", "run-your-own-node.md")
    assert "On behalf of" in design
    assert "affiliation" in design
    assert "On behalf of" in org
    assert "ohm okh attribute" in org
    assert "People → Organisations" in org
    assert "ohm federation lists subscribe" in node
    assert "superseded" in node
    assert "removed" in node
    assert "ohm federation lists marks" in node


def test_selfhost_guide_points_at_people_guides():
    page = _read("docs-site", "docs", "guides", "run-your-own-node.md")
    assert "manage-people.md" in page
    assert "publish-for-an-organisation.md" in page


def test_architecture_pages_do_not_leave_registration_as_only_the_mode():
    identity = _read("docs", "architecture", "identity-model.md")
    routes = _read("docs", "architecture", "route-authorization.md")
    modes = _read("docs", "architecture", "security-modes.md")
    assert "Shielded mode refuses registration" not in identity
    assert "`invite`" in identity and "overrides" in identity
    assert "gated by `SecurityPolicy.open_registration`, not by a key" not in routes
    assert "`invite`" in routes and "`closed`" in routes
    assert "overrides" in modes

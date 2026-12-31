"""Identity CLI — manage API keys and accounts against the OHM server.

Backed by the ``/api/identity`` surface. When the server enforces write auth
(peacetime production), management calls need an admin key: set ``OHM_API_KEY``
and it is sent as ``Authorization: Bearer``.
"""

from __future__ import annotations

from typing import Any, Optional

import click
import httpx

from .base import CLIContext, auth_headers, format_llm_output
from .decorators import standard_cli_command

_IDENTITY_PREFIX = "/v1/api/identity"


@click.group()
def identity_group() -> None:
    """Manage API keys and accounts.

    Examples:
      ohm identity whoami
      ohm identity keys create --name ci --permission write
      ohm identity accounts create --name "MIT FabLab" --kind space
    """
    pass


def _url(cli_ctx: CLIContext, path: str) -> str:
    base = cli_ctx.config.server_url.rstrip("/")
    return f"{base}{_IDENTITY_PREFIX}{path}"


async def _request(
    cli_ctx: CLIContext,
    method: str,
    path: str,
    json: Optional[dict] = None,
) -> dict:
    async with httpx.AsyncClient(
        timeout=cli_ctx.config.timeout, headers=auth_headers()
    ) as client:
        response = await client.request(method, _url(cli_ctx, path), json=json)
        if response.status_code == httpx.codes.CONFLICT:
            # The server says what is in the way; the bare status does not.
            raise click.ClickException(response.json()["detail"])
        if response.status_code == httpx.codes.UNPROCESSABLE_ENTITY:
            # A sentence, or a list when a field has the wrong shape
            detail = response.json().get("detail")
            if isinstance(detail, str):
                raise click.ClickException(detail)
        response.raise_for_status()
        return response.json()


def _handle_auth_error(cli_ctx: CLIContext, exc: httpx.HTTPStatusError) -> bool:
    """Print a helpful hint for 401/403; return True if handled."""
    if exc.response.status_code in (401, 403):
        cli_ctx.log(
            "Not authorized. Set OHM_API_KEY to an admin key "
            "(the server enforces auth for this operation).",
            "error",
        )
        return True
    return False


@identity_group.command(name="security-policy")
@standard_cli_command(help_text="Show the active security mode policy.", async_cmd=True)
@click.pass_context
async def security_policy_cmd(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Show OHM_SECURITY_MODE knobs for this deployment."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/security-policy")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Security mode: {result.get('mode')}", "success")
    for key in (
        "require_auth_for_writes",
        "custodial_keys_allowed",
        "grant_ttl_days",
        "recovery",
        "trust_bootstrap",
        "mdns_advertise",
        "metadata_logging",
        "registry_attestations",
        "anonymous_submission_allowed",
        "open_registration",
        "registration",
        "node_name",
        "operator_name",
    ):
        click.echo(f"  {key}: {result.get(key)}")


@identity_group.command()
@standard_cli_command(help_text="Show the current identity.", async_cmd=True)
@click.pass_context
async def whoami(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Display the account + permissions behind OHM_API_KEY."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/whoami")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Account: {result.get('account_id')}", "info")
    cli_ctx.log(f"Key: {result.get('name')}", "info")
    cli_ctx.log(f"Permissions: {', '.join(result.get('permissions', []))}", "success")


@identity_group.command(name="registration")
@click.option(
    "--set",
    "registration",
    type=click.Choice(["open", "invite", "closed"]),
    required=True,
    help="Who may register: open, invite, or closed.",
)
@standard_cli_command(
    help_text="Set who may register on this node. Requires an admin key.",
    async_cmd=True,
)
@click.pass_context
async def registration_cmd(
    ctx: click.Context,
    registration: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Override the security mode's default for self-service registration."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "PUT",
            "/registration",
            json={"registration": registration},
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Registration: {result.get('registration')}", "success")


@identity_group.group(name="invite")
def invite_group() -> None:
    """Mint, list, and revoke invite links."""
    pass


@invite_group.command(name="mint")
@click.option(
    "--ttl-days", required=True, type=int, help="Days until the link expires."
)
@click.option(
    "--use-limit",
    type=int,
    default=None,
    help="How many people may use the link. Omit for no limit.",
)
@standard_cli_command(
    help_text="Mint an invite link. Requires coordinate on this node. The token is shown once.",
    async_cmd=True,
)
@click.pass_context
async def invite_mint(
    ctx: click.Context,
    ttl_days: int,
    use_limit: Optional[int],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Mint a multi-use invite. Copy the link; it is not shown again."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    body: dict = {"ttl_days": ttl_days}
    if use_limit is not None:
        body["use_limit"] = use_limit
    try:
        result = await _request(cli_ctx, "POST", "/invites", json=body)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    token = result.get("token")
    cli_ctx.log(f"Invite {result.get('invite_id')}", "success")
    click.echo(f"  /register?invite={token}")


@invite_group.command(name="list")
@standard_cli_command(
    help_text="List invite links. Requires coordinate on this node.",
    async_cmd=True,
)
@click.pass_context
async def invite_list(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List invites. Tokens are not repeated."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/invites")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    for row in result:
        state = "revoked" if row.get("revoked") else "active"
        click.echo(
            f"  {row.get('invite_id')}  {state}  uses={row.get('uses')}  "
            f"limit={row.get('use_limit')}  expires={row.get('expires_at')}"
        )


@invite_group.command(name="revoke")
@click.argument("invite_id")
@standard_cli_command(
    help_text="Revoke an invite link. Requires coordinate on this node.",
    async_cmd=True,
)
@click.pass_context
async def invite_revoke(
    ctx: click.Context,
    invite_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Revoke an invite so it can no longer register anyone."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", f"/invites/{invite_id}/revoke")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Revoked {invite_id}", "success")


@identity_group.group(name="setup-link")
def setup_link_group() -> None:
    """One-time links to add a person, or let a locked-out member back in."""
    pass


@setup_link_group.command(name="create")
@click.option("--name", "display_name", help="Add a new person with this display name")
@click.option("--account-id", help="Or an account that is already on the node")
@click.option(
    "--admin",
    is_flag=True,
    help="Or the first admin, on a node that has none. Open the link yourself.",
)
@click.option(
    "--ttl-days",
    type=click.IntRange(1, 30),
    default=None,
    help="Days until it expires. Default: 7 for a new person, 1 otherwise.",
)
@standard_cli_command(
    help_text="Create a one-time setup or reset link. Shown once.", async_cmd=True
)
@click.pass_context
async def setup_link_create(
    ctx: click.Context,
    display_name: Optional[str],
    account_id: Optional[str],
    admin: bool,
    ttl_days: Optional[int],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Create a link for a new person, an account, or a node's first admin.

    Needs an admin key. A new link for an account replaces its last one.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    if [bool(display_name), bool(account_id), admin].count(True) != 1:
        raise click.UsageError("Give one of --name, --account-id or --admin")
    asked = {
        "display_name": display_name,
        "account_id": account_id,
        "first_admin": admin or None,
        "ttl_days": ttl_days,
    }
    body = {name: value for name, value in asked.items() if value is not None}
    try:
        result = await _request(cli_ctx, "POST", "/setup-links", json=body)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"{result['kind'].capitalize()} link for account {result['account_id']}",
        "success",
    )
    click.echo(f"  /setup#{result['token']}")
    click.echo(
        "  Put your node's web address in front, and "
        + ("open it yourself. " if admin else "send it to that person only. ")
        + f"It works once, until {result['expires_at']} UTC."
    )


@setup_link_group.command(name="list")
@standard_cli_command(
    help_text="List each account's latest setup or reset link.", async_cmd=True
)
@click.pass_context
async def setup_link_list(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Newest first. The links themselves are not repeated."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/setup-links")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Links ({len(result)})", "success")
    for row in result:
        click.echo(
            f"  {row['account_id']}  {row['display_name']}  [{row['status']}]  "
            + ("makes them an admin  " if row["admin"] else "")
            + f"expires={row['expires_at']}"
        )


@setup_link_group.command(name="revoke")
@click.argument("account_id")
@standard_cli_command(
    help_text="Cancel an account's setup or reset link.", async_cmd=True
)
@click.pass_context
async def setup_link_revoke(
    ctx: click.Context,
    account_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Cancel the link, by account id, so that nobody can use it."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", f"/setup-links/{account_id}/revoke")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Cancelled the link for account {account_id}", "success")


@identity_group.command(name="signup-stats")
@standard_cli_command(
    help_text="Show how many people signed up, signed in and recovered each day.",
    async_cmd=True,
)
@click.pass_context
async def signup_stats(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """The last 30 days, newest first, with why attempts did not work.

    Needs an admin key, or a coordinator's. Counts only: never who. Days are UTC.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        days = await _request(cli_ctx, "GET", "/signup-stats")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(days, cli_ctx))
        return
    if not days:
        click.echo("Nobody has tried to sign up or sign in during the last 30 days.")
    for day in days:
        warnings = [
            text
            for flag, text in (
                ("nobody_joined", "people tried to join and none could"),
                ("server_fault", "the node broke"),
            )
            if day[flag]
        ]
        click.echo(day["date"] + (f"  ! {', and '.join(warnings)}" if warnings else ""))
        for action in ("sign_up", "sign_in", "recovery"):
            tally = day[action]
            counts = [
                f"{tally[name]} {name}"
                for name in ("opened", "succeeded", "refused", "failed")
                if tally[name]
            ]
            if counts:
                click.echo(f"  {action.replace('_', '-')}: {', '.join(counts)}")
            for reason, n in sorted(tally["reasons"].items(), key=lambda r: -r[1]):
                click.echo(f"    {n} {reason}")


@identity_group.command(name="coordinate")
@click.argument("subject_did")
@standard_cli_command(
    help_text="Grant coordinate on this node. Requires an admin key. Prints the expiry.",
    async_cmd=True,
)
@click.pass_context
async def coordinate_cmd(
    ctx: click.Context,
    subject_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Make someone a coordinator. The grant lasts 180 days in every mode."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx, "POST", "/coordinate", json={"subject_did": subject_did}
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Coordinator {subject_did}", "success")
    click.echo(f"  expires {result.get('expires_at')}")


@identity_group.group(name="affiliate")
def affiliate_group() -> None:
    """Affiliate people to an organisation you administer."""
    pass


@affiliate_group.command(name="add")
@click.argument("subject_did")
@click.option("--space", "space_did", required=True, help="Organisation DID")
@standard_cli_command(
    help_text="Affiliate a person. You must be that organisation's admin. Prints the expiry.",
    async_cmd=True,
)
@click.pass_context
async def affiliate_add(
    ctx: click.Context,
    subject_did: str,
    space_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Issue a space-scoped publish grant. The lifetime follows the security mode."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/affiliations",
            json={"space_did": space_did, "subject_did": subject_did},
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Affiliated {subject_did}", "success")
    click.echo(f"  expires {result.get('expires_at')}")


@affiliate_group.command(name="revoke")
@click.argument("grant_id")
@standard_cli_command(
    help_text="Unaffiliate a person. You must be that organisation's admin.",
    async_cmd=True,
)
@click.pass_context
async def affiliate_revoke(
    ctx: click.Context,
    grant_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Revoke the publish grant. Records already signed keep their provenance."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "DELETE", f"/affiliations/{grant_id}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Unaffiliated {grant_id}", "success")


@affiliate_group.command(name="renew")
@click.argument("grant_id")
@standard_cli_command(
    help_text="Renew an affiliation. You must be that organisation's admin. Prints the new expiry.",
    async_cmd=True,
)
@click.pass_context
async def affiliate_renew(
    ctx: click.Context,
    grant_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Replace the grant with a fresh one for the mode's full lifetime."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", f"/affiliations/{grant_id}/renew")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Renewed {grant_id}", "success")
    click.echo(f"  expires {result.get('expires_at')}")


@identity_group.command()
@click.option("--display-name", required=True, help="How you want to be credited.")
@standard_cli_command(help_text="Register yourself on a node.", async_cmd=True)
@click.pass_context
async def register(
    ctx: click.Context,
    display_name: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Mint an account, a person DID and a first key on the configured server.

    Needs no credential — that is the point. Use it against a node you do not
    operate. The token is shown once and never again; save it before moving on.

    The website signs a person in with a username and password instead. This
    command still prints a token, for scripts, for one release.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx, "POST", "/register", json={"display_name": display_name}
        )
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            # The node says whether it is closed or invite-only, and who to ask.
            cli_ctx.log(e.response.json()["detail"], "error")
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Account: {result.get('account_id')}", "info")
    cli_ctx.log(f"DID: {result.get('did')}", "info")
    cli_ctx.log(f"Token: {result.get('key', {}).get('token')}", "success")
    cli_ctx.log(
        "Save that token now — it is not stored and cannot be shown again.", "warning"
    )


@identity_group.command()
@click.option(
    "--code", required=True, help="The recovery code you saved at registration."
)
@standard_cli_command(
    help_text="Recover an account with its recovery code.", async_cmd=True
)
@click.pass_context
async def recover(
    ctx: click.Context,
    code: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Trade a recovery code for a new key on the same account and DID.

    Every key the account already had is revoked, and a fresh recovery code is
    issued — save the new one, the old one is spent. The website recovery sets
    a new password instead of printing a token. This command still prints one,
    for one release.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", "/recover", json={"code": code})
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            cli_ctx.log("That recovery code is not valid.", "error")
            return
        if e.response.status_code == 403:
            cli_ctx.log(e.response.json()["detail"], "error")
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Account: {result.get('account_id')}", "info")
    cli_ctx.log(f"DID: {result.get('did')}", "info")
    cli_ctx.log(f"Token: {result.get('key', {}).get('token')}", "success")
    cli_ctx.log(f"New recovery code: {result.get('recovery_code')}", "success")
    cli_ctx.log(
        "Your previous keys are revoked and the old recovery code is spent. "
        "Save both of the values above now.",
        "warning",
    )


@identity_group.command()
@standard_cli_command(help_text="Change your own password.", async_cmd=True)
@click.pass_context
async def password(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Change the password of the account that OHM_API_KEY belongs to.

    Asks for the current password and the new one, and shows neither. They are
    not options, because a command line is kept in the shell's history. Signs
    out every browser. Your keys and your recovery code keep working.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    current = click.prompt("Current password", hide_input=True, err=True)
    new = click.prompt(
        "New password", hide_input=True, confirmation_prompt=True, err=True
    )
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/password",
            json={"current_password": current, "new_password": new},
        )
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise click.ClickException(
                "Not signed in. Set OHM_API_KEY to a key from your own account page."
            )
        if e.response.status_code in (403, 422, 429):
            raise click.ClickException(e.response.json()["detail"])
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(result["message"], "success")


@identity_group.group(name="scripts")
def scripts_group() -> None:
    """Scripts that use this node, each with its own account and key.

    Needs an admin key. A script reads what a signed-in member can, and changes
    only its own records.
    """
    pass


async def _script_request(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    method: str,
    path: str = "",
    json: Optional[dict] = None,
) -> Any:
    """The answer, or None when there is nothing left to print."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, method, f"/scripts{path}", json=json)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return None
        raise
    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return None
    return result


def _print_script_key(cli_ctx: CLIContext, done: str, script: dict) -> None:
    cli_ctx.log(f"{done} {script['name']} ({script['id']})", "success")
    cli_ctx.log(f"Expires: {script['key_expires_at']} UTC", "success")
    cli_ctx.log(f"Key (store now, shown once): {script['token']}", "warning")


_script_days = click.option(
    "--days",
    type=click.IntRange(min=1),
    help="Days until the key expires. The longest a key can last depends on the node.",
)


@scripts_group.command(name="add")
@click.option("--name", required=True, help="What the script is for")
@click.option(
    "--access",
    type=click.Choice(["read", "write"]),
    default="read",
    show_default=True,
    help="write also reads",
)
@_script_days
@standard_cli_command(
    help_text="Add a script and print its key. Shown once.", async_cmd=True
)
@click.pass_context
async def scripts_add(
    ctx: click.Context,
    name: str,
    access: str,
    days: Optional[int],
    verbose: bool,
    output_format: str,
    **_: Any,
) -> None:
    """Give a script its own account and key."""
    body = {"name": name, "access": access, "days": days}
    script = await _script_request(ctx, verbose, output_format, "POST", json=body)
    if script:
        _print_script_key(ctx.obj, "Added", script)


@scripts_group.command(name="list")
@standard_cli_command(
    help_text="List scripts and when their keys expire.", async_cmd=True
)
@click.pass_context
async def scripts_list(
    ctx: click.Context, verbose: bool, output_format: str, **_: Any
) -> None:
    """List every script on the node."""
    scripts = await _script_request(ctx, verbose, output_format, "GET")
    if scripts is None:
        return
    ctx.obj.log(f"Scripts ({len(scripts)})", "success")
    for script in scripts:
        state = "disabled" if script["disabled"] else script["access"]
        expires = script["key_expires_at"] or "no working key"
        click.echo(f"  {script['id']}  {script['name']}  [{state}]  expires={expires}")


@scripts_group.command(name="replace-key")
@click.argument("script_id")
@_script_days
@standard_cli_command(
    help_text="Give a script a new key. The old one stops at once.", async_cmd=True
)
@click.pass_context
async def scripts_replace_key(
    ctx: click.Context,
    script_id: str,
    days: Optional[int],
    verbose: bool,
    output_format: str,
    **_: Any,
) -> None:
    """Replace the key. The script keeps its records.

    Without --days, the new key lasts as long as the old one did.
    """
    script = await _script_request(
        ctx,
        verbose,
        output_format,
        "POST",
        f"/{script_id}/replace-key",
        {"days": days},
    )
    if script:
        _print_script_key(ctx.obj, "Replaced the key of", script)


@scripts_group.command(name="disable")
@click.argument("script_id")
@standard_cli_command(help_text="Stop a script for good.", async_cmd=True)
@click.pass_context
async def scripts_disable(
    ctx: click.Context, script_id: str, verbose: bool, output_format: str, **_: Any
) -> None:
    """Refuse a script's key from now on. Its records stay. It cannot be undone."""
    script = await _script_request(
        ctx, verbose, output_format, "POST", f"/{script_id}/disable"
    )
    if script:
        ctx.obj.log(f"Disabled {script['name']} ({script['id']})", "success")


@identity_group.group(name="keys")
def keys_group() -> None:
    """Create, list, and revoke API keys."""
    pass


@keys_group.command(name="create")
@standard_cli_command(help_text="Mint a new API key.", async_cmd=True)
@click.option("--name", required=True, help="Human-readable key name")
@click.option(
    "--permission",
    "permissions",
    multiple=True,
    default=("read",),
    help="Permission to grant (repeatable): read|write|admin|domain:x",
)
@click.option("--account-id", help="Owning account id (defaults to root account)")
@click.pass_context
async def keys_create(
    ctx: click.Context,
    name: str,
    permissions: tuple,
    account_id: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Mint an API key; the token is shown only once."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    payload = {"name": name, "permissions": list(permissions)}
    if account_id:
        payload["account_id"] = account_id
    try:
        result = await _request(cli_ctx, "POST", "/keys", json=payload)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Created key {result.get('key_id')}", "success")
    cli_ctx.log(f"Expires: {result.get('expires_at') or 'never'}", "success")
    cli_ctx.log(f"Token (store now, shown once): {result.get('token')}", "warning")


@keys_group.command(name="list")
@standard_cli_command(help_text="List API keys.", async_cmd=True)
@click.pass_context
async def keys_list(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List API keys (tokens are never shown)."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/keys")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"API keys ({len(result)})", "success")
    for key in result:
        state = "revoked" if key.get("revoked") else "active"
        perms = ", ".join(key.get("permissions", []))
        owner = key.get("owner") or {}
        named = f"  {owner.get('name') or owner['id']}" if owner else ""
        click.echo(
            f"  {key.get('key_id')}  {key.get('name')}  [{state}]  {perms}{named}"
        )


@keys_group.command(name="revoke")
@standard_cli_command(help_text="Revoke an API key by id.", async_cmd=True)
@click.argument("key_id")
@click.pass_context
async def keys_revoke(
    ctx: click.Context,
    key_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Revoke an API key."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "DELETE", f"/keys/{key_id}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Revoked key {key_id}", "success")


@keys_group.command(name="revoke-others")
@standard_cli_command(
    help_text="Revoke every other key on your account.", async_cmd=True
)
@click.pass_context
async def keys_revoke_others(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Kill every key on your account except the one in OHM_API_KEY.

    For when a key went somewhere it should not have and you would rather not
    enumerate them one at a time.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    result = await _request(cli_ctx, "POST", "/keys/revoke-others")
    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(result.get("message", "Done"), "success")


@keys_group.command(name="renew")
@click.argument("key_id")
@standard_cli_command(help_text="Extend a key's expiry.", async_cmd=True)
@click.pass_context
async def keys_renew(
    ctx: click.Context,
    key_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Push a key's expiry out, keeping the same token."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    result = await _request(cli_ctx, "POST", f"/keys/{key_id}/renew")
    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Expires: {result.get('expires_at')}", "success")


@identity_group.group(name="accounts")
def accounts_group() -> None:
    """Create, list and disable accounts, and choose who is an admin."""
    pass


@accounts_group.command(name="create")
@standard_cli_command(help_text="Create an account.", async_cmd=True)
@click.option("--name", "display_name", required=True, help="Display name")
@click.option(
    "--kind",
    type=click.Choice(["person", "space"]),
    default="person",
    help="Account kind",
)
@click.pass_context
async def accounts_create(
    ctx: click.Context,
    display_name: str,
    kind: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Create a person or space account."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    payload = {"display_name": display_name, "kind": kind}
    try:
        result = await _request(cli_ctx, "POST", "/accounts", json=payload)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Created account {result.get('id')} ({result.get('kind')})", "success")


@accounts_group.command(name="list")
@click.option(
    "--unused",
    is_flag=True,
    help="Only accounts nobody can sign in to: no username, key or identity.",
)
@standard_cli_command(help_text="List accounts.", async_cmd=True)
@click.pass_context
async def accounts_list(
    ctx: click.Context,
    unused: bool,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List accounts."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx, "GET", "/accounts?unused=true" if unused else "/accounts"
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Accounts ({len(result)})", "success")
    for acc in result:
        state = "disabled" if acc.get("disabled") else "active"
        if acc.get("admin"):
            state += ", admin"
        if acc.get("lost_admin_did"):
            state += f", admin grant no longer works: {acc['lost_admin_did']}"
        if acc.get("link_kind") == "setup":
            state += ", cannot sign in yet"
        click.echo(
            f"  {acc.get('id')}  {acc.get('display_name')}  "
            f"({acc.get('kind')})  [{state}]"
        )


@accounts_group.command(name="disable")
@standard_cli_command(help_text="Disable an account by id.", async_cmd=True)
@click.argument("account_id")
@click.pass_context
async def accounts_disable(
    ctx: click.Context,
    account_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Disable an account."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", f"/accounts/{account_id}/disable")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Disabled account {account_id}", "success")


@accounts_group.command(name="make-admin")
@standard_cli_command(help_text="Make an account an admin.", async_cmd=True)
@click.argument("account_id")
@click.pass_context
async def accounts_make_admin(
    ctx: click.Context,
    account_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Make an account an admin, by account id.

    They enter their password in the browser to use it. OHM_API_KEY must be an
    admin key.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "PUT", f"/accounts/{account_id}/admin")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"{account_id} is an admin", "success")


@accounts_group.command(name="remove-admin")
@standard_cli_command(help_text="Remove an account's admin role.", async_cmd=True)
@click.argument("account_id")
@click.pass_context
async def accounts_remove_admin(
    ctx: click.Context,
    account_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Stop an account being an admin, and revoke its admin keys.

    Refused for the only admin on the node.
    """
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "DELETE", f"/accounts/{account_id}/admin")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"{account_id} is no longer an admin", "success")


@identity_group.group(name="identities")
def identities_group() -> None:
    """Mint, show, and rotate self-sovereign identities (did:key)."""
    pass


@identities_group.command(name="create")
@standard_cli_command(help_text="Mint an identity for an account.", async_cmd=True)
@click.option("--account-id", required=True, help="Owning account id")
@click.option(
    "--kind", type=click.Choice(["person", "space"]), default="person", help="Kind"
)
@click.option("--name", "display_name", default="", help="Display name")
@click.pass_context
async def identities_create(
    ctx: click.Context,
    account_id: str,
    kind: str,
    display_name: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Mint an Ed25519 did:key bound to an account."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    payload = {"account_id": account_id, "kind": kind, "display_name": display_name}
    try:
        result = await _request(cli_ctx, "POST", "/identities", json=payload)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Minted identity {result.get('did')}", "success")


@identities_group.command(name="show")
@standard_cli_command(help_text="Show an identity by DID.", async_cmd=True)
@click.argument("did")
@click.pass_context
async def identities_show(
    ctx: click.Context,
    did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Show a held identity record."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", f"/identities/{did}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"DID: {result.get('did')}", "info")
    cli_ctx.log(
        f"Kind: {result.get('kind')}  Account: {result.get('account_id')}", "info"
    )
    cli_ctx.log(f"Links: {len(result.get('links_in', []))}", "success")


@identities_group.command(name="rotate")
@standard_cli_command(help_text="Rotate an identity's key.", async_cmd=True)
@click.argument("did")
@click.pass_context
async def identities_rotate(
    ctx: click.Context,
    did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Rotate to a fresh keypair, linking old -> new."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "POST", f"/identities/{did}/rotate")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Rotated {did} -> {result.get('did')}", "success")


@identity_group.group(name="grants")
def grants_group() -> None:
    """Issue, list, and revoke capability grants."""
    pass


@grants_group.command(name="issue")
@standard_cli_command(help_text="Issue a capability grant.", async_cmd=True)
@click.option("--subject-did", required=True, help="DID the grant is for")
@click.option(
    "--permission",
    "permissions",
    multiple=True,
    default=("read",),
    help="Permission to grant (repeatable). Never admin: see accounts make-admin",
)
@click.option("--scope-kind", default="node", help="Scope kind: node|space|pool|record")
@click.option("--scope-target", required=True, help="Scope target (DID / pool / hash)")
@click.option("--issuer-did", default=None, help="Issuer DID (defaults to node)")
@click.option("--ttl-days", type=int, default=None, help="Lifetime in days")
@click.option(
    "--floor",
    "coarse_floor",
    multiple=True,
    help="Coarse floor permission (repeatable): read|write|domain:x",
)
@click.pass_context
async def grants_issue(
    ctx: click.Context,
    subject_did: str,
    permissions: tuple,
    scope_kind: str,
    scope_target: str,
    issuer_did: Optional[str],
    ttl_days: Optional[int],
    coarse_floor: tuple,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Issue a signed capability grant."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    payload: dict = {
        "subject_did": subject_did,
        "permissions": list(permissions),
        "scope": {"kind": scope_kind, "target": scope_target},
    }
    if issuer_did:
        payload["issuer_did"] = issuer_did
    if ttl_days is not None:
        payload["ttl_days"] = ttl_days
    if coarse_floor:
        payload["coarse_floor"] = list(coarse_floor)
    try:
        result = await _request(cli_ctx, "POST", "/grants", json=payload)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Issued grant {result.get('grant_id')}", "success")
    cli_ctx.log(f"  expires: {result.get('expires_at')}", "info")


@grants_group.command(name="list")
@standard_cli_command(help_text="List grants for a subject DID.", async_cmd=True)
@click.option("--subject-did", required=True, help="Subject DID to list grants for")
@click.pass_context
async def grants_list(
    ctx: click.Context,
    subject_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List capability grants held for a subject."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", f"/grants?subject_did={subject_did}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Grants ({len(result)})", "success")
    for grant in result:
        scope = grant.get("scope", {})
        perms = ", ".join(grant.get("permissions", []))
        click.echo(
            f"  {grant.get('grant_id')}  {scope.get('kind')}:{scope.get('target')}"
            f"  [{perms}]  exp {grant.get('expires_at')}"
        )


@grants_group.command(name="revoke")
@standard_cli_command(help_text="Revoke a grant by id.", async_cmd=True)
@click.argument("grant_id")
@click.pass_context
async def grants_revoke(
    ctx: click.Context,
    grant_id: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Revoke a capability grant."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "DELETE", f"/grants/{grant_id}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Revoked grant {grant_id}", "success")


@grants_group.command(name="bootstrap-edge")
@standard_cli_command(
    help_text="Self-issue a genesis grant on the local node (edge bootstrap).",
    async_cmd=True,
)
@click.option("--subject-did", required=True, help="Subject DID (signs its own grant)")
@click.pass_context
async def grants_bootstrap_edge(
    ctx: click.Context,
    subject_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Isolated-edge bootstrap: subject self-issues write on the local node."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            f"/grants/bootstrap-edge?subject_did={subject_did}",
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Bootstrapped edge grant {result.get('grant_id')}", "success")


@identity_group.group(name="spaces")
def spaces_group() -> None:
    """Claim and inspect space admin bindings (TOFU)."""
    pass


@spaces_group.command(name="claim")
@standard_cli_command(
    help_text="TOFU-claim a SPACE identity for a PERSON admin.", async_cmd=True
)
@click.option("--space-did", required=True, help="Space DID to claim")
@click.option("--admin-did", required=True, help="Person DID who will administer it")
@click.pass_context
async def spaces_claim(
    ctx: click.Context,
    space_did: str,
    admin_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Bind a person as admin of a space (first claimer wins)."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/spaces/claim",
            json={"space_did": space_did, "admin_did": admin_did},
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Claimed {space_did} for admin {admin_did}", "success")


@spaces_group.command(name="show")
@standard_cli_command(help_text="Show the claim for a space DID.", async_cmd=True)
@click.argument("space_did")
@click.pass_context
async def spaces_show(
    ctx: click.Context,
    space_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Show who administers a space."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", f"/spaces/{space_did}/claim")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"Space {result.get('space_did')} admin={result.get('admin_did')}", "info"
    )


@spaces_group.command(name="list")
@standard_cli_command(help_text="List space claims on this node.", async_cmd=True)
@click.pass_context
async def spaces_list(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List all space claims."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/spaces")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Space claims ({len(result)})", "success")
    for claim in result:
        click.echo(f"  {claim.get('space_did')}  admin={claim.get('admin_did')}")


@identity_group.group(name="attestations")
def attestations_group() -> None:
    """Issue and inspect durable attestations (certification / reputation)."""
    pass


@attestations_group.command(name="issue")
@standard_cli_command(help_text="Issue a signed attestation.", async_cmd=True)
@click.option("--type", "att_type", required=True, help="Attestation type")
@click.option("--subject-did", required=True, help="Subject DID the claim is about")
@click.option("--issuer-did", default=None, help="Issuer DID (default: local node)")
@click.option("--content-hash", default=None, help="Optional content / bundle hash")
@click.pass_context
async def attestations_issue(
    ctx: click.Context,
    att_type: str,
    subject_did: str,
    issuer_did: Optional[str],
    content_hash: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Issue a durable signed attestation."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    body: dict = {"type": att_type, "subject_did": subject_did}
    if issuer_did:
        body["issuer_did"] = issuer_did
    if content_hash:
        body["content_hash"] = content_hash
    try:
        result = await _request(cli_ctx, "POST", "/attestations", json=body)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"Issued {result.get('type')} attestation {result.get('attestation_id')}",
        "success",
    )


@attestations_group.command(name="certify")
@standard_cli_command(
    help_text="Certify a release (firm DID → bundle hash → version).", async_cmd=True
)
@click.option(
    "--subject-did", required=True, help="Firm / space DID standing behind it"
)
@click.option("--bundle-hash", required=True, help="R3 bundle hash (sha256:...)")
@click.option("--version", required=True, help="Release version string")
@click.option("--issuer-did", default=None, help="Issuer DID (default: local node)")
@click.option(
    "--manifest-content-hash",
    default=None,
    help="Design content hash (so the attestation rides federation catalog)",
)
@click.pass_context
async def attestations_certify(
    ctx: click.Context,
    subject_did: str,
    bundle_hash: str,
    version: str,
    issuer_did: Optional[str],
    manifest_content_hash: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Issue a certified attestation over a pin-record bundle hash."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    body: dict = {
        "subject_did": subject_did,
        "bundle_hash": bundle_hash,
        "version": version,
    }
    if issuer_did:
        body["issuer_did"] = issuer_did
    if manifest_content_hash:
        body["manifest_content_hash"] = manifest_content_hash
    try:
        result = await _request(cli_ctx, "POST", "/attestations/certify", json=body)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"Certified {bundle_hash} as {version} for {subject_did} "
        f"({result.get('attestation_id')})",
        "success",
    )


@attestations_group.command(name="list")
@standard_cli_command(help_text="List attestations.", async_cmd=True)
@click.option("--subject-did", default=None, help="Filter by subject DID")
@click.option("--content-hash", default=None, help="Filter by content / bundle hash")
@click.pass_context
async def attestations_list(
    ctx: click.Context,
    subject_did: Optional[str],
    content_hash: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List attestations, optionally filtered."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    params = []
    if subject_did:
        params.append(f"subject_did={subject_did}")
    if content_hash:
        params.append(f"content_hash={content_hash}")
    path = "/attestations" + (f"?{'&'.join(params)}" if params else "")
    try:
        result = await _request(cli_ctx, "GET", path)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Attestations ({len(result)})", "success")
    for att in result:
        click.echo(
            f"  {att.get('type')}  subject={att.get('subject_did')}  "
            f"hash={att.get('content_hash')}"
        )


@identity_group.command(name="reputation")
@standard_cli_command(
    help_text="Show known-type attestations about a subject (reputation).",
    async_cmd=True,
)
@click.argument("subject_did")
@click.pass_context
async def reputation(
    ctx: click.Context,
    subject_did: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List signature-valid known-type attestations about a subject."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", f"/reputation/{subject_did}")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Reputation for {subject_did} ({len(result)})", "success")
    for att in result:
        click.echo(
            f"  {att.get('type')}  by={att.get('issuer_did')}  "
            f"hash={att.get('content_hash')}"
        )


@identity_group.group(name="bindings")
def bindings_group() -> None:
    """Optional domain / OAuth bindings (online convenience layer)."""
    pass


@bindings_group.command(name="domain-start")
@standard_cli_command(
    help_text="Start a domain binding; print the .well-known document to host.",
    async_cmd=True,
)
@click.option("--subject-did", required=True, help="DID to bind")
@click.option("--domain", required=True, help="Domain host (e.g. example.org)")
@click.pass_context
async def bindings_domain_start(
    ctx: click.Context,
    subject_did: str,
    domain: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Issue a domain-bind challenge and well-known document."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/bindings/domain",
            json={"subject_did": subject_did, "domain": domain},
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Host this at {result.get('well_known_url')}", "success")
    click.echo(format_llm_output(result.get("well_known_document"), cli_ctx))


@bindings_group.command(name="domain-verify")
@standard_cli_command(
    help_text="Verify a domain binding by fetching .well-known/ohm-did.json.",
    async_cmd=True,
)
@click.option("--subject-did", required=True, help="DID that started the bind")
@click.option("--domain", required=True, help="Domain host")
@click.pass_context
async def bindings_domain_verify(
    ctx: click.Context,
    subject_did: str,
    domain: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Fetch and validate the well-known document, then mark verified."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/bindings/domain/verify",
            json={"subject_did": subject_did, "domain": domain},
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"Verified {result.get('external_id')} for {result.get('subject_did')}",
        "success",
    )


@bindings_group.command(name="oauth")
@standard_cli_command(
    help_text="Record an OAuth/OIDC binding (after IdP verification).",
    async_cmd=True,
)
@click.option("--subject-did", required=True, help="DID to bind")
@click.option("--provider", required=True, help="IdP name (github, google, orcid, …)")
@click.option("--external-subject", required=True, help="IdP subject / username")
@click.pass_context
async def bindings_oauth(
    ctx: click.Context,
    subject_did: str,
    provider: str,
    external_subject: str,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Persist an external IdP subject binding."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(
            cli_ctx,
            "POST",
            "/bindings/oauth",
            json={
                "subject_did": subject_did,
                "provider": provider,
                "external_subject": external_subject,
            },
        )
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(
        f"Bound {result.get('external_id')} to {result.get('subject_did')}",
        "success",
    )


@bindings_group.command(name="list")
@standard_cli_command(help_text="List identity bindings.", async_cmd=True)
@click.option("--subject-did", default=None, help="Filter by subject DID")
@click.pass_context
async def bindings_list(
    ctx: click.Context,
    subject_did: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List domain/OAuth bindings."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    path = "/bindings" + (f"?subject_did={subject_did}" if subject_did else "")
    try:
        result = await _request(cli_ctx, "GET", path)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Bindings ({len(result)})", "success")
    for b in result:
        flag = "verified" if b.get("verified") else "pending"
        click.echo(
            f"  {b.get('kind')}  {b.get('external_id')}  "
            f"subject={b.get('subject_did')}  [{flag}]"
        )


@identity_group.group(name="directory")
def directory_group() -> None:
    """Trust-on-follow directory (peacetime registry posture)."""
    pass


@directory_group.command(name="publish")
@standard_cli_command(
    help_text="Publish or refresh a directory entry for a DID.", async_cmd=True
)
@click.option("--did", required=True, help="DID to publish")
@click.option("--name", "display_name", default="", help="Display name")
@click.option("--base-url", default=None, help="Federation base URL")
@click.option("--domain", default=None, help="Bound domain (optional)")
@click.pass_context
async def directory_publish(
    ctx: click.Context,
    did: str,
    display_name: str,
    base_url: Optional[str],
    domain: Optional[str],
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """Publish a trust-on-follow directory entry."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    body: dict = {"did": did, "display_name": display_name}
    if base_url:
        body["base_url"] = base_url
    if domain:
        body["domain"] = domain
    try:
        result = await _request(cli_ctx, "POST", "/directory", json=body)
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Published directory entry for {did}", "success")


@directory_group.command(name="list")
@standard_cli_command(help_text="List the trust-on-follow directory.", async_cmd=True)
@click.pass_context
async def directory_list(
    ctx: click.Context,
    verbose: bool,
    output_format: str,
    use_llm: bool,
    llm_provider: str,
    llm_model: Optional[str],
    quality_level: str,
    strict_mode: bool,
) -> None:
    """List known DIDs in the local directory."""
    cli_ctx: CLIContext = ctx.obj
    cli_ctx.verbose = verbose
    try:
        result = await _request(cli_ctx, "GET", "/directory")
    except httpx.HTTPStatusError as e:
        if _handle_auth_error(cli_ctx, e):
            return
        raise

    if output_format == "json":
        click.echo(format_llm_output(result, cli_ctx))
        return
    cli_ctx.log(f"Directory ({len(result)})", "success")
    for entry in result:
        click.echo(
            f"  {entry.get('did')}  name={entry.get('display_name')}  "
            f"domain={entry.get('domain')}  "
            f"bindings={len(entry.get('verified_bindings') or [])}"
        )

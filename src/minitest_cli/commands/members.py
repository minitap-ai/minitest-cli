"""`minitest members`: who can reach the app, e.g. to pick schedule report recipients."""

from typing import Annotated, Any

import httpx
import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands._response_errors import (
    EXIT_NETWORK_ERROR,
    EXIT_NOT_FOUND,
    extract_detail,
)
from minitest_cli.commands.user_story_helpers import get_app_flag, is_json_mode, run_api_call
from minitest_cli.commands.user_story_helpers import get_settings
from minitest_cli.core.app_context import resolve_app_id
from minitest_cli.core.auth import require_auth
from minitest_cli.core.config import Settings
from minitest_cli.models.tenant_roles import TenantRole
from minitest_cli.utils.output import output, print_error, print_info, print_table

app = typer.Typer(name="members", help="Workspace members.", no_args_is_help=True)

UNAVAILABLE_MESSAGE = "Listing members is not available on this server yet."


async def _members_response(settings: Settings, app_id: str) -> httpx.Response:
    async with ApiClient(settings) as client:
        return await client.get(f"/api/v1/apps/{app_id}/members")


async def fetch_members(settings: Settings, app_id: str) -> list[dict[str, Any]]:
    resp = await _members_response(settings, app_id)
    if resp.status_code == 404:
        print_error(UNAVAILABLE_MESSAGE)
        raise typer.Exit(code=EXIT_NOT_FOUND)
    if resp.status_code >= 400:
        print_error(f"Failed to list members ({resp.status_code}): {extract_detail(resp)}")
        raise typer.Exit(code=EXIT_NETWORK_ERROR)
    return resp.json()


async def member_emails(settings: Settings, app_id: str) -> dict[str, str]:
    """User id to email, or nothing when members can't be read: labels only, never blocking."""
    try:
        resp = await _members_response(settings, app_id)
    except httpx.HTTPError:
        return {}
    if resp.status_code >= 400:
        return {}
    return {str(m.get("userId")): str(m.get("email")) for m in resp.json()}


def find_member(members: list[dict[str, Any]], ref: str) -> dict[str, Any] | None:
    wanted = ref.strip().casefold()
    for member in members:
        if member.get("userId") == ref.strip() or str(member.get("email", "")).casefold() == wanted:
            return member
    return None


@app.command(name="list")
def list_members(
    role: Annotated[
        list[TenantRole] | None,
        typer.Option("--role", help="Only members with this role (repeatable)."),
    ] = None,
    app_ref: Annotated[
        str | None,
        typer.Option("--app", help="App ID or name; the same as the global --app."),
    ] = None,
) -> None:
    """List the members who can reach the app (--app): email, role and user ID."""
    settings = get_settings()
    require_auth(settings)
    app_id = resolve_app_id(settings, app_ref or get_app_flag())
    members = run_api_call(fetch_members(settings, app_id))
    if role:
        members = [m for m in members if m.get("role") in role]
    if is_json_mode():
        output(members, json_mode=True)
        return
    if not members:
        print_info("No member matches.")
        return
    rows = [[str(m.get("email")), str(m.get("role")), str(m.get("userId"))] for m in members]
    print_table(["Email", "Role", "User ID"], rows, title="Members")

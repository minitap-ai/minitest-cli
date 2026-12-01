"""Connector commands shared by both kinds: list, get, rename, rotate-token, revoke, activity."""

from typing import Annotated

import typer

from minitest_cli.commands.app_network_helpers import fail, is_json_mode
from minitest_cli.commands.connector_helpers import (
    ConnectorRef,
    TenantOpt,
    allowed_domains,
    call,
    connectors_path,
    find_connector,
    kind_of,
    resolve_tenant,
)
from minitest_cli.commands.connector_render import (
    render_connector,
    render_events,
    render_list,
    render_token,
)
from minitest_cli.utils.confirm import confirm_or_exit
from minitest_cli.utils.output import print_json, print_success


def list_connectors(tenant: TenantOpt = None) -> None:
    """List the workspace's connectors, agent and VPN, with their status."""
    settings, tenant_id = resolve_tenant(tenant)
    render_list(call(settings, "GET", connectors_path(tenant_id)))


def get_connector(ref: ConnectorRef, tenant: TenantOpt = None) -> None:
    """Show one connector: status, domains, ports, machines or VPN state."""
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    render_connector(call(settings, "GET", connectors_path(tenant_id, f"/{connector['id']}")))


def rename(
    ref: ConnectorRef,
    name: Annotated[str, typer.Option("--name", help="New display name.")],
    tenant: TenantOpt = None,
) -> None:
    """Rename a connector."""
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    path = connectors_path(tenant_id, f"/{connector['id']}")
    updated = call(settings, "PATCH", path, {"name": name.strip()})
    if not is_json_mode():
        print_success(f"Connector renamed to {updated['name']}.")
    render_connector(updated)


def rotate_token(
    ref: ConnectorRef,
    yes: Annotated[bool, typer.Option("--yes", help="Confirm the rotation.")] = False,
    tenant: TenantOpt = None,
) -> None:
    """Issue a new token for an agent connector; machines on the old one disconnect."""
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    if kind_of(connector) == "vpn":
        raise fail(
            "A VPN connector has no token to rotate: use 'connector replace-credentials' instead."
        )
    confirm_or_exit(yes, f"Rotating the token of '{connector['name']}' disconnects its machines")
    path = connectors_path(tenant_id, f"/{connector['id']}/rotate-token")
    rotated = call(settings, "POST", path)
    render_token(rotated, allowed_domains(connector), settings.api_url)


def revoke(
    ref: ConnectorRef,
    yes: Annotated[bool, typer.Option("--yes", help="Confirm the revocation.")] = False,
    tenant: TenantOpt = None,
) -> None:
    """Revoke a connector for good: it disconnects and every app routed through it is switched off.

    A VPN connector leaves the VPN and its credentials are deleted.
    """
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    confirm_or_exit(yes, f"Revoking '{connector['name']}' (it cannot be undone)")
    call(settings, "DELETE", connectors_path(tenant_id, f"/{connector['id']}"))
    if is_json_mode():
        print_json({"revoked": True, "id": connector["id"], "name": connector["name"]})
        return
    print_success(f"Connector revoked: {connector['name']}.")


def activity(
    ref: Annotated[
        str | None, typer.Argument(help="Connector name or id; the whole workspace if omitted.")
    ] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=200, help="Max events.")] = 30,
    tenant: TenantOpt = None,
) -> None:
    """Audit trail of the workspace's connectors and app settings, newest first."""
    settings, tenant_id = resolve_tenant(tenant)
    connectors = call(settings, "GET", connectors_path(tenant_id))["connectors"]
    params: dict[str, str | int] = {"limit": limit}
    if ref:
        params["connectorId"] = find_connector(settings, tenant_id, ref)["id"]
    events_path = f"/api/v1/tenants/{tenant_id}/private-network/events"
    events = call(settings, "GET", events_path, params=params)
    render_events(events, {c["id"]: c["name"] for c in connectors})

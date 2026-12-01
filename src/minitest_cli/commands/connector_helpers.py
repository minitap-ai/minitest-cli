"""Workspace connector plumbing: tenant resolution, API calls, lookup and VPN reason texts."""

import asyncio
from typing import Annotated, Any

import typer

from minitest_cli.commands.app_network_helpers import call_api, fail
from minitest_cli.commands.env_helpers import resolve_app_and_tenant
from minitest_cli.core.auth import (
    SessionRevokedError,
    load_or_refresh_credentials,
    load_token,
    require_auth,
)
from minitest_cli.core.config import Settings
from minitest_cli.core.tenants import fetch_user_tenants, resolve_tenant_id

VPN_UNAVAILABLE = "VPN connectors need the OWNER or ADMIN role and the feature on this workspace"
CONNECTOR_ADMIN_ONLY = "Only workspace owners and admins can manage connectors."
API_KEY_REFUSED = (
    "Connectors cannot be managed with an API key (mtk_…): run 'minitest auth login' as a "
    "workspace owner or admin"
)
# The gateway joins the VPN, then dials the probe host: it can take about a minute.
VPN_TEST_TIMEOUT = 120.0

TenantOpt = Annotated[
    str | None,
    typer.Option("--tenant", help="Workspace ID; defaults to the --app's, else your only one."),
]
ConnectorRef = Annotated[str, typer.Argument(help="Connector name or id (see 'connector list').")]

_REASONS = {
    "wrong_credentials": "The VPN refused this username or password.",
    "server_unreachable": (
        "We couldn't reach your VPN server. Check its address and that it accepts "
        "connections from the internet."
    ),
    "mfa_required": (
        "This VPN account asks for a one-time code. Add its TOTP seed, or use an account "
        "without push or SSO sign-in."
    ),
    "dns_failed": "Connected to the VPN, but {host} doesn't resolve. Check the VPN's DNS server.",
    "host_unreachable": "Connected to the VPN, but {host}:{port} doesn't answer.",
    "relay_unreachable": (
        "Your VPN sends all traffic through your network and blocks connect.minitap.ai:443. "
        "Allow it, or use a split-tunnel profile."
    ),
    "profile_invalid": (
        "This file isn't a valid {protocol} profile, or it contains commands or file paths "
        "Minitap doesn't run."
    ),
    "range_conflict": (
        "Your VPN routes addresses Minitap uses internally (10.0.0.0/18, 192.168.0.0/17). "
        "Ask for a profile that only routes your internal hosts."
    ),
    "unknown": "Something went wrong while connecting to your VPN.",
}
_PROTOCOL_NAMES = {"wireguard": "WireGuard", "openvpn": "OpenVPN"}


def reason_text(
    reason: str | None,
    *,
    host: str | None = None,
    port: int | None = None,
    protocol: str | None = None,
) -> str:
    template = _REASONS.get(reason or "unknown", _REASONS["unknown"])
    return template.format(
        host=host or "your internal host",
        port=port or 443,
        protocol=_PROTOCOL_NAMES.get(protocol or "", "VPN"),
    )


def resolve_tenant(tenant: str | None) -> tuple[Settings, str]:
    settings: Settings = typer.Context.settings  # type: ignore[attr-defined]
    require_auth(settings)
    if tenant:
        return settings, tenant
    app_flag: str | None = typer.Context.app_flag  # type: ignore[attr-defined]
    if app_flag or settings.app_id:
        return settings, asyncio.run(resolve_app_and_tenant(settings, app_flag))[1]
    tenants = asyncio.run(fetch_user_tenants(settings))
    return settings, resolve_tenant_id(settings, None, tenants)


def connectors_path(tenant_id: str, suffix: str = "") -> str:
    return f"/api/v1/tenants/{tenant_id}/private-network/connectors{suffix}"


def call(
    settings: Settings,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    vpn: bool = False,
    **kwargs: Any,
) -> Any:
    token = user_token(settings)
    if token.startswith("mtk_"):
        forbidden = API_KEY_REFUSED
    else:
        forbidden = VPN_UNAVAILABLE if vpn else CONNECTOR_ADMIN_ONLY
    return call_api(settings, method, path, body, forbidden=forbidden, token=token, **kwargs)


def user_token(settings: Settings) -> str:
    """Connector routes refuse API keys: prefer the OAuth session over MINITEST_API_KEY."""
    if settings.token:
        return settings.token
    try:
        creds = load_or_refresh_credentials(settings) if settings.api_key else None
    except SessionRevokedError:
        creds = None
    return creds.access_token if creds else load_token(settings)


def find_connector(settings: Settings, tenant_id: str, ref: str) -> dict[str, Any]:
    """Find a workspace connector by id, or by name (case-insensitive)."""
    connectors = call(settings, "GET", connectors_path(tenant_id))["connectors"]
    by_id = [c for c in connectors if c["id"] == ref]
    matches = by_id or [c for c in connectors if c["name"].casefold() == ref.casefold()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        ids = ", ".join(c["id"] for c in matches)
        raise fail(f"Several connectors are named '{ref}': pass one of these ids instead: {ids}.")
    names = ", ".join(c["name"] for c in connectors) or "none"
    raise fail(f"No connector named '{ref}'. Connectors of this workspace: {names}.", 4)


def kind_of(connector: dict[str, Any]) -> str:
    return connector.get("kind") or "agent"


def allowed_domains(connector: dict[str, Any]) -> list[str]:
    """What the connector lets devices reach: its VPN allowlist, or its machines' union."""
    if kind_of(connector) == "vpn":
        return connector.get("allowedDomains") or []
    instances = connector.get("instances") or []
    return list(dict.fromkeys(d for i in instances for d in i["allowedDomains"]))


def allowed_ports(connector: dict[str, Any]) -> list[int]:
    if kind_of(connector) == "vpn":
        return connector.get("ports") or []
    instances = connector.get("instances") or []
    return list(dict.fromkeys(p for i in instances for p in i["ports"]))


def phase_of(connector: dict[str, Any]) -> str:
    """VPN gateway phase; before testing-service reports one, the relay status is all we have."""
    gateway = connector.get("gateway")
    if gateway:
        return gateway["phase"]
    return "connected" if connector["status"] == "online" else "connecting"

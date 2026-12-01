"""VPN connector commands: test, replace-credentials, set-domains, and the VPN half of create."""

from typing import Annotated, Any

import typer

from minitest_cli.commands.app_network_helpers import fail, is_json_mode, merge_domains
from minitest_cli.commands.connector_helpers import (
    VPN_TEST_TIMEOUT,
    ConnectorRef,
    TenantOpt,
    allowed_domains,
    allowed_ports,
    call,
    connectors_path,
    find_connector,
    kind_of,
    reason_text,
    resolve_tenant,
)
from minitest_cli.commands.connector_render import render_connector
from minitest_cli.commands.connector_vpn_input import (
    PasswordStdinOpt,
    ProfileOpt,
    ProtocolOpt,
    TotpOpt,
    UsernameOpt,
    read_credentials,
)
from minitest_cli.core.config import Settings
from minitest_cli.utils.output import print_info, print_json, print_success

DOMAIN_PATTERN = r"^(\*\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z]([a-z0-9-]{0,61}[a-z0-9])?$"
MAX_DOMAINS = 64

ProbeHostOpt = Annotated[
    str | None,
    typer.Option(
        "--probe-host", help="Internal host the test reaches through the VPN (default: 1st domain)."
    ),
]
ProbePortOpt = Annotated[
    int | None,
    typer.Option(
        "--probe-port", min=1, max=65535, help="Port of the probe host (default: 1st port)."
    ),
]


def validated_domains(domains: list[str]) -> list[str]:
    return merge_domains(
        [], add=domains, remove=None, clear=False, pattern=DOMAIN_PATTERN, max_domains=MAX_DOMAINS
    )


def probe_target(
    domains: list[str], ports: list[int], host: str | None, port: int | None
) -> tuple[str, int]:
    """The test dials one internal host; a wildcard can't be dialed."""
    if host and host.startswith("*."):
        raise fail("--probe-host must be one host the test can dial, not a *. wildcard.")
    host = host or next((d for d in domains if not d.startswith("*.")), None)
    if not host:
        raise fail("Every domain is a wildcard: pass --probe-host <an internal host> to test.")
    return host, port or (ports or [443])[0]


def run_test(
    settings: Settings, tenant_id: str, credentials: dict[str, Any], host: str, port: int
) -> dict[str, Any]:
    """Join the VPN from a throwaway gateway and reach host:port; nothing is saved."""
    print_info(f"Testing the connection to {host}:{port}… this can take up to a minute.")
    body = {**credentials, "probeHost": host, "probePort": port}
    path = connectors_path(tenant_id, "/vpn/test")
    result = call(settings, "POST", path, body, vpn=True, timeout=VPN_TEST_TIMEOUT)
    if not result["ok"]:
        result["text"] = reason_text(
            result.get("reason"), host=host, port=port, protocol=credentials["protocol"]
        )
    return result


def require_success(result: dict[str, Any], action: str) -> None:
    if not result["ok"]:
        if is_json_mode():
            print_json({"test": result, "saved": False})
        raise fail(f"Connection test failed, {action}: {result['text']}")


def test(
    protocol: ProtocolOpt = None,
    profile: ProfileOpt = None,
    username: UsernameOpt = None,
    password_stdin: PasswordStdinOpt = False,
    totp: TotpOpt = False,
    probe_host: Annotated[
        str, typer.Option("--probe-host", help="Internal host to reach through the VPN.")
    ] = "",
    probe_port: Annotated[int, typer.Option("--probe-port", min=1, max=65535)] = 443,
    tenant: TenantOpt = None,
) -> None:
    """Test VPN credentials: join the VPN and reach --probe-host. Nothing is saved."""
    if not probe_host:
        raise fail("Pass --probe-host <an internal host to reach through the VPN>.")
    probe_target([], [], probe_host, probe_port)
    credentials = read_credentials(protocol, profile, username, password_stdin, totp)
    settings, tenant_id = resolve_tenant(tenant)
    result = run_test(settings, tenant_id, credentials, probe_host, probe_port)
    if is_json_mode():
        print_json(result)
    if not result["ok"]:
        raise fail(f"Connection test failed: {result['text']}")
    if not is_json_mode():
        print_success(f"Connected: we joined your VPN and reached {probe_host}:{probe_port}.")


def create_vpn(
    name: str,
    credentials: dict[str, Any],
    domains: list[str],
    ports: list[int],
    probe: tuple[str | None, int | None],
    tenant: str | None,
) -> None:
    domains = validated_domains(domains)
    if not domains:
        raise fail("A VPN connector needs at least one --domain: devices reach only those.")
    ports = list(dict.fromkeys(ports)) or [443]
    host, port = probe_target(domains, ports, *probe)
    settings, tenant_id = resolve_tenant(tenant)
    require_success(run_test(settings, tenant_id, credentials, host, port), "nothing was saved")
    body = {"kind": "vpn", "name": name, **credentials, "allowedDomains": domains, "ports": ports}
    created = call(settings, "POST", connectors_path(tenant_id), body, vpn=True)
    if not is_json_mode():
        print_success(f"VPN connector saved: {created['name']} is connecting to your VPN.")
        print_info("Follow it with 'minitest private-network connector get <name>'.")
    render_connector(created)


def replace_credentials(
    ref: ConnectorRef,
    protocol: ProtocolOpt = None,
    profile: ProfileOpt = None,
    username: UsernameOpt = None,
    password_stdin: PasswordStdinOpt = False,
    totp: TotpOpt = False,
    probe_host: ProbeHostOpt = None,
    probe_port: ProbePortOpt = None,
    tenant: TenantOpt = None,
) -> None:
    """Replace a VPN connector's profile and credentials, after a successful connection test.

    The connector leaves the VPN and joins it again with them; runs that need it wait meanwhile.
    """
    credentials = read_credentials(protocol, profile, username, password_stdin, totp)
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    if kind_of(connector) != "vpn":
        raise fail("Only a VPN connector has credentials; an agent connector uses 'rotate-token'.")
    host, port = probe_target(
        allowed_domains(connector), allowed_ports(connector), probe_host, probe_port
    )
    require_success(run_test(settings, tenant_id, credentials, host, port), "nothing was changed")
    path = connectors_path(tenant_id, f"/{connector['id']}/vpn-credentials")
    updated = call(settings, "PUT", path, credentials, vpn=True)
    if not is_json_mode():
        print_success("Credentials replaced: the connector reconnects with them.")
    render_connector(updated)

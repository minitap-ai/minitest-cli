"""'minitest private-network connector': the workspace connectors, agent and VPN."""

from enum import StrEnum
from typing import Annotated

import typer

from minitest_cli.commands import connector_manage, connector_vpn
from minitest_cli.commands.app_network_helpers import fail, is_json_mode, merge_domains
from minitest_cli.commands.connector_helpers import (
    ConnectorRef,
    TenantOpt,
    call,
    connectors_path,
    find_connector,
    kind_of,
    resolve_tenant,
)
from minitest_cli.commands.connector_render import render_connector, render_token
from minitest_cli.commands.connector_vpn_input import (
    PasswordStdinOpt,
    ProfileOpt,
    ProtocolOpt,
    TotpOpt,
    UsernameOpt,
    read_credentials,
)
from minitest_cli.utils.output import print_success

app = typer.Typer(
    name="private-network",
    help=(
        "Workspace private network: the connectors test devices reach internal domains through. "
        "Managing them needs the OWNER or ADMIN role. Route an app through one with "
        "'minitest apps private-network set'."
    ),
    no_args_is_help=True,
)
connector_app = typer.Typer(
    name="connector",
    help=(
        "Connectors: an agent you install in your network, or a VPN connector Minitap runs "
        "from VPN credentials."
    ),
    no_args_is_help=True,
)
app.add_typer(connector_app)


class ConnectorKind(StrEnum):
    agent = "agent"
    vpn = "vpn"


DomainOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--domain",
        help="Internal domain devices may reach (repeatable): host, or *.host for its subdomains.",
    ),
]
PortOpt = Annotated[
    list[int] | None,
    typer.Option("--port", min=1, max=65535, help="Port devices may reach (repeatable)."),
]


def create(
    name: Annotated[str, typer.Option("--name", help="Display name, e.g. 'Staging VPN'.")],
    kind: Annotated[
        ConnectorKind,
        typer.Option("--kind", help="agent: install it in your network; vpn: Minitap runs it."),
    ] = ConnectorKind.agent,
    domain: DomainOpt = None,
    port: PortOpt = None,
    protocol: ProtocolOpt = None,
    profile: ProfileOpt = None,
    username: UsernameOpt = None,
    password_stdin: PasswordStdinOpt = False,
    totp: TotpOpt = False,
    probe_host: connector_vpn.ProbeHostOpt = None,
    probe_port: connector_vpn.ProbePortOpt = None,
    tenant: TenantOpt = None,
) -> None:
    """Create a connector.

    agent: prints its token once, with the command that installs it (--domain fills its
    allowlist).

    vpn: tests the connection first and saves only on success. Needs --protocol, --profile and
    at least one --domain; OpenVPN also needs --username and the password ($MINITEST_VPN_PASSWORD,
    --password-stdin or a hidden prompt).
    """
    if kind is ConnectorKind.vpn:
        credentials = read_credentials(protocol, profile, username, password_stdin, totp)
        probe = (probe_host, probe_port)
        connector_vpn.create_vpn(name, credentials, domain or [], port or [], probe, tenant)
        return
    if protocol or profile or username or password_stdin or totp or port or probe_host:
        raise fail("VPN options need --kind vpn.")
    domains = connector_vpn.validated_domains(domain or [])
    settings, tenant_id = resolve_tenant(tenant)
    created = call(settings, "POST", connectors_path(tenant_id), {"name": name.strip()})
    render_token(created, domains, settings.api_url)


def set_domains(
    ref: ConnectorRef,
    domain: DomainOpt = None,
    remove_domain: Annotated[
        list[str] | None, typer.Option("--remove-domain", help="Domain to drop (repeatable).")
    ] = None,
    clear_domains: Annotated[
        bool, typer.Option("--clear-domains", help="Drop every current domain before --domain.")
    ] = False,
    port: Annotated[
        list[int] | None,
        typer.Option("--port", min=1, max=65535, help="Ports (repeatable); replaces the current."),
    ] = None,
    tenant: TenantOpt = None,
) -> None:
    """Change the domains and ports a VPN connector lets devices reach.

    An agent connector's allowlist is set on its machine ('service install --allow').
    """
    if not any([domain, remove_domain, clear_domains, port]):
        raise fail("Nothing to change: pass --domain, --remove-domain, --clear-domains or --port.")
    settings, tenant_id = resolve_tenant(tenant)
    connector = find_connector(settings, tenant_id, ref)
    if kind_of(connector) != "vpn":
        raise fail(
            "An agent connector's domains are set on its machine: "
            "sudo minitest-connector service install --allow '<domains>'."
        )
    domains = merge_domains(
        connector.get("allowedDomains") or [],
        add=domain,
        remove=remove_domain,
        clear=clear_domains,
        pattern=connector_vpn.DOMAIN_PATTERN,
        max_domains=connector_vpn.MAX_DOMAINS,
    )
    if not domains:
        raise fail("A VPN connector needs at least one domain.")
    body = {"allowedDomains": domains, "ports": list(dict.fromkeys(port or connector["ports"]))}
    path = connectors_path(tenant_id, f"/{connector['id']}")
    updated = call(settings, "PATCH", path, body, vpn=True)
    if not is_json_mode():
        print_success("Domains updated.")
    render_connector(updated)


connector_app.command(name="list")(connector_manage.list_connectors)
connector_app.command(name="get")(connector_manage.get_connector)
connector_app.command(name="create")(create)
connector_app.command(name="test")(connector_vpn.test)
connector_app.command(name="replace-credentials")(connector_vpn.replace_credentials)
connector_app.command(name="set-domains")(set_domains)
connector_app.command(name="rename")(connector_manage.rename)
connector_app.command(name="rotate-token")(connector_manage.rotate_token)
connector_app.command(name="revoke")(connector_manage.revoke)
connector_app.command(name="activity")(connector_manage.activity)

"""Human and --json output of the workspace connector commands."""

from typing import Any

from minitest_cli.commands.app_network_helpers import domain_list, is_json_mode
from minitest_cli.commands.connector_helpers import (
    allowed_domains,
    allowed_ports,
    kind_of,
    phase_of,
    reason_text,
)
from minitest_cli.utils.output import print_info, print_json, print_table, print_warning

_MACOS_INSTALL = "brew install minitap-ai/tap/minitest-connector"
_INSTALL_SH = "https://raw.githubusercontent.com/minitap-ai/minitest-connector/main/install.sh"
_LINUX_INSTALL = f"curl -fsSL {_INSTALL_SH} | sh"
# The connector defaults to the production relay; dev tokens only work on the dev relay.
_DEV_RELAY_URL = "wss://connect.dev.minitap.ai/v1/connect"


def _ports(ports: list[int]) -> str:
    return ", ".join(str(p) for p in ports) or "-"


def state_text(connector: dict[str, Any]) -> str:
    if kind_of(connector) == "agent":
        return connector["status"]
    phase = phase_of(connector)
    return "connecting" if phase == "pending" else phase


def _vpn_error(connector: dict[str, Any]) -> str | None:
    gateway = connector.get("gateway") or {}
    if gateway.get("phase") != "error":
        return None
    domains = [d for d in allowed_domains(connector) if not d.startswith("*.")]
    return reason_text(
        gateway.get("reason"),
        host=domains[0] if domains else None,
        port=(allowed_ports(connector) or [443])[0],
        protocol=connector.get("vpnProtocol"),
    )


def render_list(listing: dict[str, Any]) -> None:
    connectors = listing["connectors"]
    if is_json_mode():
        print_json(listing)
        return
    if not connectors:
        print_info("No connector yet: add one with 'minitest private-network connector create'.")
        return
    rows = [
        [
            c["name"],
            kind_of(c),
            state_text(c),
            domain_list(allowed_domains(c)),
            _ports(allowed_ports(c)),
            c.get("lastSeenAt") or "-",
            c["id"],
        ]
        for c in connectors
    ]
    headers = ["Name", "Kind", "Status", "Domains", "Ports", "Last seen", "ID"]
    print_table(headers, rows, title="Connectors")


def render_connector(connector: dict[str, Any]) -> None:
    error = _vpn_error(connector)
    if is_json_mode():
        print_json({**connector, "errorMessage": error} if error else connector)
        return
    vpn = kind_of(connector) == "vpn"
    kind = f"VPN ({connector.get('vpnProtocol')}), hosted by Minitap" if vpn else "agent"
    print(f"Name: {connector['name']}")  # noqa: T201
    print(f"ID: {connector['id']}")  # noqa: T201
    print(f"Kind: {kind}")  # noqa: T201
    print(f"Status: {state_text(connector)}")  # noqa: T201
    print(f"Domains: {domain_list(allowed_domains(connector))}")  # noqa: T201
    print(f"Ports: {_ports(allowed_ports(connector))}")  # noqa: T201
    if vpn:
        last = (connector.get("gateway") or {}).get("lastConnectedAt")
        print(f"Last connected: {last or 'not connected yet'}")  # noqa: T201
    else:
        print(f"Token: {connector.get('tokenPrefix', '')}…")  # noqa: T201
        for i in connector.get("instances") or []:
            print(f"Machine: {i['hostname']} · {i['os']}/{i['arch']} · {i['version']}")  # noqa: T201
        print(f"Last seen: {connector.get('lastSeenAt') or 'never'}")  # noqa: T201
    if error:
        print_warning(error)


def install_command(token: str, domains: list[str], api_url: str) -> str:
    allow = ",".join(domains) or "<your-internal-domains>"
    relay = f" \\\n  --relay {_DEV_RELAY_URL}" if ".dev." in api_url else ""
    return (
        f"sudo minitest-connector service install \\\n  --token {token} \\\n"
        f"  --allow '{allow}'{relay}"
    )


def render_token(connector: dict[str, Any], domains: list[str], api_url: str) -> None:
    command = install_command(connector["token"], domains, api_url)
    if is_json_mode():
        print_json({**connector, "installCommand": command})
        return
    print_warning("This token is shown once: copy it now, it cannot be read again.")
    print(f"Connector: {connector['name']} ({connector['id']})")  # noqa: T201
    print(f"Token: {connector['token']}\n")  # noqa: T201
    print("1. Install the connector on a Mac or Linux machine inside your network:")  # noqa: T201
    print(f"   macOS: {_MACOS_INSTALL}\n   Linux: {_LINUX_INSTALL}")  # noqa: T201
    print("2. Run it as a service:")  # noqa: T201
    print(command)  # noqa: T201
    print_info("It shows as online in 'minitest private-network connector list' within seconds.")


def render_events(events: list[dict[str, Any]], names: dict[str, str]) -> None:
    if is_json_mode():
        print_json(events)
        return
    if not events:
        print_info("No activity yet.")
        return
    rows = [
        [
            e["createdAt"],
            e["event"],
            names.get(e.get("connectorId") or "", e.get("connectorId") or "-"),
            e.get("appId") or "-",
            e.get("actorIp") or "-",
        ]
        for e in events
    ]
    print_table(["When", "Event", "Connector", "App", "IP"], rows, title="Activity")

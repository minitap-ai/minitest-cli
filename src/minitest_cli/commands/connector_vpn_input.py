"""Read VPN credentials without ever taking a secret from the command line.

The profile comes from a file or stdin; the password and TOTP seed from an env var,
stdin or a hidden prompt. Error messages never echo a value.
"""

import base64
import getpass
import os
import re
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from minitest_cli.commands.app_network_helpers import fail

PASSWORD_ENV = "MINITEST_VPN_PASSWORD"
TOTP_ENV = "MINITEST_VPN_TOTP_SEED"
# Sent base64-encoded: the edge firewall rejects request bodies holding file paths.
_PROFILE_MAX_BYTES = 65536
_BASE32 = re.compile(r"^[A-Z2-7]+=*$")


class VpnProtocol(StrEnum):
    wireguard = "wireguard"
    openvpn = "openvpn"


ProtocolOpt = Annotated[
    VpnProtocol | None, typer.Option("--protocol", help="VPN type: wireguard or openvpn.")
]
ProfileOpt = Annotated[
    str | None,
    typer.Option(
        "--profile", help="WireGuard .conf or OpenVPN .ovpn file, or '-' to read it from stdin."
    ),
]
UsernameOpt = Annotated[str | None, typer.Option("--username", help="OpenVPN account username.")]
PasswordStdinOpt = Annotated[
    bool,
    typer.Option(
        "--password-stdin",
        help=f"Read the OpenVPN password from stdin. Else ${PASSWORD_ENV}, else a hidden prompt.",
    ),
]
TotpOpt = Annotated[
    bool,
    typer.Option(
        "--totp",
        help=(
            "The account asks for a one-time code: read its TOTP seed (the secret behind the QR "
            f"code, not a 6-digit code) from ${TOTP_ENV}, else a hidden prompt."
        ),
    ),
]


def stdin_is_tty() -> bool:
    return sys.stdin.isatty()


def _read_profile(source: str) -> str:
    if source == "-":
        if stdin_is_tty():
            raise fail("--profile - reads the profile from stdin: pipe the file in.")
        profile = sys.stdin.read()
    else:
        path = Path(source).expanduser()
        if not path.is_file():
            raise fail(f"No profile file at {source}.")
        profile = path.read_text(encoding="utf-8")
    data = profile.strip().encode("utf-8")
    if not data:
        raise fail("The VPN profile is empty.")
    if len(data) > _PROFILE_MAX_BYTES:
        raise fail(f"The VPN profile is too large: {len(data)} bytes (max {_PROFILE_MAX_BYTES}).")
    return base64.b64encode(data).decode("ascii")


def _hidden_prompt(label: str, hint: str) -> str:
    if not stdin_is_tty():
        raise fail(hint)
    return getpass.getpass(f"{label} (hidden): ")


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.read().rstrip("\r\n")
    else:
        password = os.environ.get(PASSWORD_ENV) or _hidden_prompt(
            "VPN password",
            f"OpenVPN needs a password: set ${PASSWORD_ENV} or pipe it with --password-stdin.",
        )
    if not password:
        raise fail("The VPN password is empty.")
    return password


def _read_totp() -> str:
    seed = os.environ.get(TOTP_ENV) or _hidden_prompt(
        "TOTP seed", f"--totp needs the seed: set ${TOTP_ENV}."
    )
    seed = re.sub(r"\s+", "", seed)
    if not seed.lower().startswith("otpauth://") and not _BASE32.match(seed.upper()):
        raise fail("A TOTP seed is a base32 string or an otpauth:// URL, not a 6-digit code.")
    return seed


def read_credentials(
    protocol: VpnProtocol | None,
    profile: str | None,
    username: str | None,
    password_stdin: bool,
    totp: bool,
) -> dict[str, Any]:
    """The ``{protocol, profileBase64, username?, password?, totpSeed?}`` body of VPN routes."""
    if protocol is None or not profile:
        raise fail("Pass --protocol wireguard|openvpn and --profile <file|->.")
    if profile == "-" and password_stdin:
        raise fail("Only one value can come from stdin: pass --profile as a file path.")
    if protocol is VpnProtocol.wireguard:
        if username or password_stdin or totp:
            raise fail("WireGuard takes no username, password or TOTP seed: the .conf is enough.")
        return {"protocol": protocol.value, "profileBase64": _read_profile(profile)}
    if not username or not username.strip():
        raise fail("OpenVPN needs --username.")
    body: dict[str, Any] = {
        "protocol": protocol.value,
        "profileBase64": _read_profile(profile),
        "username": username.strip(),
        "password": _read_password(password_stdin),
    }
    if totp or os.environ.get(TOTP_ENV):
        body["totpSeed"] = _read_totp()
    return body

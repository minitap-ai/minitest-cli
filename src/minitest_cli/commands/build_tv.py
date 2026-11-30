"""Checks a TV build passes before it is uploaded: Vega runs x86_64 on the cloud simulator."""

import re
from pathlib import Path

import typer

from minitest_cli.utils.output import print_error

# The Vega CLI names its packages <app>_<arch>.vpkg, one per build/<arch>-release folder.
_VPKG_ARCH = re.compile(r"_(aarch64|armv7)\.vpkg$", re.IGNORECASE)


def check_tv_upload(file: Path, platform: str, *, physical: bool) -> None:
    """Refuse a Vega upload the cloud simulator cannot install, before sending any byte."""
    if platform != "vega":
        return
    if physical:
        print_error(
            "Physical Fire TV (Vega) devices are not available yet: drop --physical to"
            " upload the x86_64 .vpkg for the Fire TV Vega simulator."
        )
        raise typer.Exit(code=1)
    arch = _VPKG_ARCH.search(file.name)
    if arch:
        print_error(
            f"{file.name} is built for {arch.group(1).lower()}, and the Fire TV Vega simulator"
            " runs x86_64: upload build/x86_64-release/<app>_x86_64.vpkg instead."
        )
        raise typer.Exit(code=1)

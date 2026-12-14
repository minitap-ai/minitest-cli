"""Tables of `minitest targets catalog`, each row with the --target that asks for it."""

from typing import Any

from minitest_cli.commands.target_rules import BROWSERS
from rich.console import Console
from rich.table import Table

from minitest_cli.models.targets import (
    ANDROID_TV,
    FIRE_OS,
    TV_PLATFORMS,
    effective_tv_families,
    tv_label,
)
from minitest_cli.utils.output import err_console, print_info

_SCREENS = {"pc": "desktop", "tablet": "tablet", "mobile": "mobile"}


def _versions(versions: list[str], default: str | None) -> str:
    return ", ".join(f"{v} (default)" if v == default else v for v in versions) or "-"


def _scoped(platform: str, app: dict[str, Any] | None) -> bool:
    return app is None or not app.get("platforms") or platform in app["platforms"]


def _tv_app(app: dict[str, Any] | None) -> bool:
    return bool(app and app.get("formFactor") == "tv")


def _tv_families(app: dict[str, Any] | None) -> list[str]:
    app = app or {}
    families = app.get("androidTvFamilies")
    return effective_tv_families(app.get("formFactor"), app.get("platforms"), families)


def _tvs(app: dict[str, Any] | None) -> list[str]:
    """The cloud TVs of a TV app, in launcher order; Android alone for an older app record.

    Its android lane has the Android TV emulator only when ``android_tv`` is one of its families.
    """
    if not _tv_app(app):
        return []
    platforms = (app or {}).get("platforms") or ["android"]
    android_tv = ANDROID_TV in _tv_families(app)
    return [p for p in TV_PLATFORMS if p in platforms and (p != "android" or android_tv)]


def _cloud_rows(catalog: dict[str, Any], app: dict[str, Any] | None) -> list[list[str]]:
    tv_app = _tv_app(app)
    rows = []
    for device in catalog.get("cloud", []):
        platform, form = device["platform"], device["formFactor"]
        if not _scoped(platform, app) or (tv_app and platform in TV_PLATFORMS):
            continue
        available = "yes" if device.get("available") else device.get("unavailableReason") or "no"
        spec = f"platform={platform}" + (f",device={form}" if form != "phone" else "")
        os = device.get("defaultOsVersion") or (device.get("osVersions") or [None])[-1]
        rows.append(
            [
                device["label"],
                _versions(device.get("osVersions", []), device.get("defaultOsVersion")),
                available,
                "-" if not device.get("available") else f"{spec},os={os}" if os else spec,
            ]
        )
    rows += [[tv_label(p), "-", "yes", f"platform={p},device=tv"] for p in _tvs(app)]
    return rows


def _model_row(label: str, platform: str, model: dict[str, Any]) -> list[str]:
    name = model.get("model", "")
    return [
        label,
        name,
        ", ".join(model.get("osVersions", [])) or "-",
        f"{model.get('availableNow', 0)} of {model.get('total', 0)}",
        f'"platform={platform},backend=physical,model={name}"',
    ]


def _fire_tv_rows(catalog: dict[str, Any]) -> list[list[str]]:
    """The farm's Fire OS sticks: the app-scoped farm view of a TV app lists its TVs.

    With no model listed (none free, or the farm silent), any farm Fire TV still takes the run.
    """
    label = tv_label("android", "physical")
    rows = [
        _model_row(label, "android", model)
        for entry in catalog.get("physical", [])
        if entry.get("platform") == "android"
        for model in entry.get("models", [])
    ]
    return rows or [[label, "any farm Fire TV", "-", "-", "platform=android,backend=physical"]]


def _physical_rows(catalog: dict[str, Any], app: dict[str, Any] | None) -> list[list[str]]:
    tv_app = _tv_app(app)
    if tv_app and FIRE_OS in _tv_families(app):
        return _fire_tv_rows(catalog)
    rows = []
    for entry in catalog.get("physical", []):
        platform = entry.get("platform", "")
        if not _scoped(platform, app) or (tv_app and platform in TV_PLATFORMS):
            continue
        rows += [_model_row(platform, platform, model) for model in entry.get("models", [])]
    return rows


def _web_rows(catalog: dict[str, Any], app: dict[str, Any] | None) -> list[list[str]]:
    if not _scoped("web", app):
        return []
    rows = []
    for browser in catalog.get("web", []):
        name = browser["browser"]
        if name not in BROWSERS:
            continue
        screens = [_SCREENS.get(str(s), str(s)) for s in browser.get("screens", [])]
        if name == "safari":
            # The catalog's mobile Safari is an iPhone, not a web target.
            screens = [s for s in screens if s != "mobile"]
            if not screens:
                continue
        versions = browser.get("versions", [])
        no_stealth = set(browser.get("noStealthVersions", []))
        shown = [f"{v} (no stealth)" if v in no_stealth else v for v in versions]
        spec = f"platform=web,browser={name}"
        if name == "safari":
            spec += f",viewport={screens[0]}"
        elif versions:
            spec += f",version={browser.get('defaultVersion') or versions[0]}"
        rows.append([name, ", ".join(screens), ", ".join(shown) or "default only", spec])
    return rows


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    """Folds instead of cutting, so a --target value is never shortened to an ellipsis."""
    table = Table(show_header=True, header_style="bold")
    for header in headers:
        table.add_column(header, overflow="fold")
    for row in rows:
        table.add_row(*row)
    Console().print(table)


def print_catalog(catalog: dict[str, Any]) -> None:
    app = catalog.get("app")
    if app:
        print_info(f"Targets for {app['name']} ({', '.join(app.get('platforms') or [])})")
    cloud = _cloud_rows(catalog, app)
    if cloud:
        _print_table(["Cloud device", "OS versions", "Available", "--target"], cloud)
    physical = _physical_rows(catalog, app)
    if physical:
        headers = ["Platform", "Physical model", "OS versions", "Free now", "--target"]
        _print_table(headers, physical)
    if catalog.get("physicalUnavailable"):
        err_console.print(f"  Physical devices: {catalog['physicalUnavailable']}")
    web = _web_rows(catalog, app)
    if web:
        _print_table(["Browser", "Screens", "Versions", "--target"], web)

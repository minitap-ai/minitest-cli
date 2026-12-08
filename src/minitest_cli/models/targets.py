from enum import StrEnum
from typing import Literal, get_args

from pydantic import model_validator

from minitest_cli.models.base import CamelModel

Platform = Literal["ios", "android", "web", "vega"]
PLATFORMS: tuple[str, ...] = get_args(Platform)
NATIVE_PLATFORMS: tuple[str, ...] = ("ios", "android", "vega")

_VIEWPORT_LABELS: dict[str, str] = {
    "mobile": "Mobile",
    "tablet": "Tablet",
    "pc": "Desktop",
}


class DeviceType(StrEnum):
    """Form factors the legacy ``--<platform>-device-type`` flags accept."""

    phone = "phone"
    tablet = "tablet"


TARGET_DEVICES = ("phone", "tablet", "tv")

# A TV per platform: Android TV (emulator pod, or a farm Fire OS stick), the Apple TV
# simulator and the Vega Virtual Device. Apple TV and Vega have no physical lane yet.
TV_PLATFORMS: tuple[str, ...] = ("android", "ios", "vega")
# The TV families a TV app's android lane runs on (apps-manager ``androidTvFamilies``):
# the Android TV emulator pod, and the farm's Fire OS sticks (``backend=physical``).
ANDROID_TV = "android_tv"
FIRE_OS = "fire_os"
CLOUD_ONLY_TVS: dict[str, str] = {"ios": "Apple TV", "vega": "Fire TV (Vega)"}
TV_LABELS: dict[str, str] = {
    "android": "Android TV",
    "ios": "Apple TV · Simulator",
    "vega": "Fire TV · Vega · Simulator",
}
_NATIVE_LABELS: dict[str, str] = {"ios": "iOS", "android": "Android", "vega": "Vega"}

Backend = Literal["cloud", "physical"]


def effective_tv_families(
    form_factor: str | None, platforms: list[str] | None, families: list[str] | None
) -> list[str]:
    """The families a TV app's android lane runs on: no record means Android TV alone.

    A phone app, or a TV app without an android lane, has none. An app record with no
    platforms is an older Android TV app.
    """
    if form_factor != "tv" or "android" not in (platforms or ["android"]):
        return []
    return list(families) if families else [ANDROID_TV]


def tv_label(platform: str, backend: str | None = None) -> str:
    """The TV a target runs on, as the webapp names it."""
    if platform == "android" and backend == "physical":
        return "Fire TV"
    return TV_LABELS.get(platform, "TV")


class BatchTarget(CamelModel):
    platform: Platform
    build_id: str | None = None
    device_type: str | None = None
    # ``None`` lets the server default to virtual devices and keeps the
    # payload of a virtual-device run unchanged.
    backend: Backend | None = None
    device_models: list[str] | None = None
    os_version: str | None = None
    browser: str | None = None
    browser_version_requested: str | None = None
    viewport: str | None = None

    @model_validator(mode="after")
    def validate_device_type(self) -> "BatchTarget":
        if self.backend == "physical" and self.platform == "web":
            raise ValueError("Physical devices are only supported for native targets.")
        if self.platform == "vega" and self.device_type != "tv":
            raise ValueError("Vega targets need deviceType tv.")
        if self.device_type is None:
            return self
        if self.device_type not in TARGET_DEVICES:
            raise ValueError(f"deviceType must be one of {', '.join(TARGET_DEVICES)}.")
        if self.platform == "web" or self.backend == "physical" or self.browser is not None:
            raise ValueError("deviceType is only supported for native cloud targets.")
        return self


def target_label(
    platform: str,
    browser: str | None,
    viewport: str | None,
    device_type: str | None = None,
) -> str:
    if platform in _NATIVE_LABELS:
        if device_type == "tv":
            return tv_label(platform)
        label = _NATIVE_LABELS[platform]
        return f"{label} · Tablet" if device_type == "tablet" else label
    if platform == "web" and browser and viewport:
        return f"{browser.title()} · {_VIEWPORT_LABELS.get(viewport.lower(), viewport)}"
    return "Web"

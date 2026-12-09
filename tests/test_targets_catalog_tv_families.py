"""`targets catalog --app` on a TV app: the Android TV emulator and the farm Fire TV per family."""

import json
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from minitest_cli.commands import targets_catalog
from minitest_cli.models.app import AppDetailResponse
from minitest_cli.models.targets import effective_tv_families
from tests._commit_transport import cli_context, make_settings, routed
from tests.test_targets_catalog import APP, CATALOG, TENANT

runner = CliRunner()

STICK = {"model": "Fire TV Stick 4K Max", "osVersions": ["11"], "total": 2, "availableNow": 1}
PIXEL = {"model": "Pixel 8", "osVersions": ["15"], "total": 3, "availableNow": 2}
FARM_STICK = "platform=android,backend=physical,model=Fire TV Stick 4K Max"
ANY_STICK = "platform=android,backend=physical"


def _farm(models: list[dict[str, Any]], *, reachable: bool = True) -> dict[str, Any]:
    stock = [{"platform": "android", "total": 2, "availableNow": 1, "models": models}]
    return {
        "available": True,
        "platforms": {"ios": True, "android": True},
        "farmReachable": reachable,
        "inventory": {"platforms": stock if reachable else []},
    }


def _invoke(tmp_path, app: dict[str, Any], farm: dict[str, Any], *, json_mode: bool = False):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/apps":
            return httpx.Response(
                200, json={"apps": [{"id": APP, "name": "Molotov", "tenantId": TENANT}]}
            )
        if path == f"/api/v1/tenants/{TENANT}/apps/{APP}":
            detail = {"id": APP, "tenantId": TENANT, "name": "Molotov", "slug": "molotov"}
            return httpx.Response(200, json={**detail, **app})
        if path == "/api/v1/targets/catalog":
            return httpx.Response(200, json=CATALOG)
        assert path == f"/api/v1/apps/{APP}/physical-devices"
        return httpx.Response(200, json=farm)

    with cli_context(make_settings(tmp_path), json_mode=json_mode), routed(handler):
        result = runner.invoke(targets_catalog.app, ["catalog"], env={"COLUMNS": "200"})
    assert result.exit_code == 0, result.output
    return result


def _tv(families: list[str] | None, platforms: tuple[str, ...] = ("android",)) -> dict[str, Any]:
    return {"platforms": list(platforms), "formFactor": "tv", "androidTvFamilies": families}


def _out(result) -> str:
    return " ".join(result.output.split())


class TestTvFamilies:
    @pytest.mark.parametrize("families", [None, ["android_tv"]])
    def test_android_tv_runs_on_the_emulator_only(self, tmp_path, families):
        out = _out(_invoke(tmp_path, _tv(families), _farm([STICK])))

        assert "Android TV" in out and "platform=android,device=tv" in out
        assert "backend=physical" not in out and "Fire TV Stick" not in out

    def test_fire_os_lists_the_farm_sticks_and_no_emulator(self, tmp_path):
        out = _out(_invoke(tmp_path, _tv(["fire_os"]), _farm([STICK])))

        assert "platform=android,device=tv" not in out and "Android TV" not in out
        assert "Fire TV" in out and f'"{FARM_STICK}"' in out and "1 of 2" in out

    def test_both_families_list_the_emulator_and_the_sticks(self, tmp_path):
        out = _out(_invoke(tmp_path, _tv(["android_tv", "fire_os"]), _farm([STICK])))

        assert "Android TV" in out and "platform=android,device=tv" in out
        assert f'"{FARM_STICK}"' in out

    def test_fire_os_without_a_listed_stick_offers_any_farm_fire_tv(self, tmp_path):
        out = _out(_invoke(tmp_path, _tv(["fire_os"]), _farm([])))

        assert "any farm Fire TV" in out and ANY_STICK in out
        assert "model=" not in out

    def test_a_silent_farm_still_offers_any_farm_fire_tv_and_says_why(self, tmp_path):
        out = _out(_invoke(tmp_path, _tv(["fire_os"]), _farm([STICK], reachable=False)))

        assert "any farm Fire TV" in out and ANY_STICK in out
        assert "the device farm did not answer" in out

    def test_apple_tv_and_vega_stay_cloud_rows_next_to_fire_tv(self, tmp_path):
        app = _tv(["fire_os"], platforms=("android", "ios", "vega"))
        out = _out(_invoke(tmp_path, app, _farm([STICK])))

        assert "Apple TV · Simulator" in out and "platform=ios,device=tv" in out
        assert "Fire TV · Vega · Simulator" in out and "platform=vega,device=tv" in out
        assert "platform=android,device=tv" not in out and f'"{FARM_STICK}"' in out
        assert "platform=ios,backend=physical" not in out

    def test_json_names_the_effective_families(self, tmp_path):
        result = _invoke(tmp_path, _tv(None), _farm([STICK]), json_mode=True)

        app = json.loads(result.stdout)["app"]
        assert app["formFactor"] == "tv" and app["androidTvFamilies"] == ["android_tv"]


class TestPhoneApp:
    def test_a_phone_app_keeps_its_phones_and_farm_models(self, tmp_path):
        app = {"platforms": ["ios", "android"], "androidTvFamilies": None}
        out = _out(_invoke(tmp_path, app, _farm([PIXEL])))

        assert "platform=ios,os=26" in out
        assert '"platform=android,backend=physical,model=Pixel 8"' in out and "2 of 3" in out
        assert "Fire TV" not in out and "device=tv" not in out


class TestEffectiveFamilies:
    @pytest.mark.parametrize(
        "form_factor,platforms,families,expected",
        [
            ("tv", ["android"], None, ["android_tv"]),
            ("tv", [], None, ["android_tv"]),
            ("tv", ["android", "ios"], ["fire_os"], ["fire_os"]),
            ("tv", ["android"], ["android_tv", "fire_os"], ["android_tv", "fire_os"]),
            ("tv", ["ios", "vega"], None, []),
            (None, ["android"], None, []),
            ("phone", ["android"], ["fire_os"], []),
        ],
    )
    def test_null_reads_as_android_tv_on_a_tv_app_only(
        self, form_factor, platforms, families, expected
    ):
        assert effective_tv_families(form_factor, platforms, families) == expected

    def test_the_app_record_reads_android_tv_families(self):
        detail = AppDetailResponse.model_validate(
            {"id": APP, "tenantId": TENANT, "name": "Molotov", "slug": "molotov",
             "platforms": ["android"], "formFactor": "tv", "androidTvFamilies": ["fire_os"]}
        )  # fmt: skip

        assert detail.android_tv_families == ["fire_os"]
        assert detail.tv_families() == ["fire_os"]
        dumped = detail.model_dump(mode="json", by_alias=True)
        assert dumped["formFactor"] == "tv" and dumped["androidTvFamilies"] == ["fire_os"]

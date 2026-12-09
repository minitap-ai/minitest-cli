"""`minitest targets models` groups the workspace's phones by model."""

import json

import httpx
from click import unstyle
from typer.testing import CliRunner

from minitest_cli.commands import targets_catalog
from tests._commit_transport import cli_context, make_settings, routed

runner = CliRunner()

APP = "a0d9820f-5136-4f70-b46b-e5966f56bfb5"
TENANT = "92a7a284-7c32-41f4-bb79-2e1a95c69c5a"
PHONES = [
    {"serial": "A", "model": "iPhone 15", "platform": "ios", "state": "available"},
    {"serial": "B", "model": "iPhone 13", "platform": "ios", "state": "leased"},
    {"serial": "C", "model": "iPhone 15", "platform": "ios", "state": "available"},
    {"serial": "D", "model": "Pixel 8", "platform": "android", "state": "available"},
]


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/v1/apps":
        return httpx.Response(200, json={"apps": [{"id": APP, "name": "News", "tenantId": TENANT}]})
    assert request.url.path == f"/api/v1/tenants/{TENANT}/physical-devices/devices"
    return httpx.Response(200, json={"items": PHONES})


def _invoke(tmp_path, *, json_mode: bool):
    with cli_context(make_settings(tmp_path), json_mode=json_mode), routed(_handler):
        result = runner.invoke(targets_catalog.app, ["models"], env={"COLUMNS": "200"})
    return result, unstyle(result.output)


class TestWorkspaceModels:
    def test_json_lists_each_model_once_with_its_phone_count(self, tmp_path):
        result, out = _invoke(tmp_path, json_mode=True)

        assert result.exit_code == 0, out
        assert json.loads(out) == [
            {"model": "Pixel 8", "platform": "android", "phones": 1},
            {"model": "iPhone 13", "platform": "ios", "phones": 1},
            {"model": "iPhone 15", "platform": "ios", "phones": 2},
        ]

    def test_table_shows_the_model_names_to_pass_to_model(self, tmp_path):
        result, out = _invoke(tmp_path, json_mode=False)

        assert result.exit_code == 0, out
        iphone_15 = next(line for line in out.splitlines() if "iPhone 15" in line)
        assert "ios" in iphone_15 and "2" in iphone_15

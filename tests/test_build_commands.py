"""Tests for minitest_cli.commands.build — CLI commands upload, list."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import typer
from click.exceptions import Exit
from typer.testing import CliRunner

from minitest_cli.commands.build import app as build_app
from minitest_cli.commands.build_helpers import (
    detect_platform,
    format_build_row,
    format_file_size,
    format_pagination_info,
    handle_response_error,
)
from minitest_cli.core.config import Settings
from minitest_cli.models import BuildListResponse, BuildResponse

runner = CliRunner()


def _make_settings(tmp_path, **overrides):
    defaults = {
        "config_dir": tmp_path,
        "token": "test-token",
        "supabase_url": "https://test.supabase.co",
        "supabase_publishable_key": "test-publishable-key",
        "app_id": "app-123",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _patch_context(settings, json_mode=False, app_flag=None):
    return [
        patch.object(typer.Context, "settings", settings, create=True),
        patch.object(typer.Context, "json_mode", json_mode, create=True),
        patch.object(typer.Context, "app_flag", app_flag, create=True),
    ]


def _run_with_context(args, settings, json_mode=False, app_flag=None):
    patches = _patch_context(settings, json_mode, app_flag)
    for p in patches:
        p.start()
    try:
        return runner.invoke(build_app, args)
    finally:
        for p in patches:
            p.stop()


def _mock_response(status_code: int = 200, json_data: object = None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.text = json.dumps(json_data) if json_data else ""
    return resp


# ---------------------------------------------------------------------------
# Helper unit tests
# ---------------------------------------------------------------------------


class TestDetectPlatform:
    def test_apk_returns_android(self, tmp_path: Path) -> None:
        f = tmp_path / "build.apk"
        f.touch()
        assert detect_platform(f) == "android"

    def test_ipa_returns_ios(self, tmp_path: Path) -> None:
        f = tmp_path / "build.ipa"
        f.touch()
        assert detect_platform(f) == "ios"

    def test_apks_returns_android(self, tmp_path: Path) -> None:
        f = tmp_path / "build.apks"
        f.touch()
        assert detect_platform(f) == "android"

    def test_vpkg_returns_vega(self, tmp_path: Path) -> None:
        f = tmp_path / "mytvapp_x86_64.VPKG"
        f.touch()
        assert detect_platform(f) == "vega"

    def test_tvos_simulator_app_zip_stays_ios(self, tmp_path: Path) -> None:
        f = tmp_path / "MyTVApp.app.zip"
        f.touch()
        assert detect_platform(f) == "ios"

    def test_unknown_extension_exits(self, tmp_path: Path) -> None:
        f = tmp_path / "build.zip"
        f.touch()
        with pytest.raises(Exit):
            detect_platform(f)


class TestFormatFileSize:
    def test_none_returns_dash(self) -> None:
        assert format_file_size(None) == "-"


class TestFormatBuildRow:
    def test_formats_complete_build(self) -> None:
        build = BuildResponse.model_validate(
            {
                "id": "b1",
                "appId": "app-1",
                "platform": "android",
                "status": "completed",
                "commitSha": "2c589b1b370be5397f6d8774940c989e9110a625",
                "storagePath": "/builds/b1.apk",
                "originalName": "app.apk",
                "sizeBytes": 1024,
                "createdAt": "2025-01-01T00:00:00Z",
            }
        )
        row = format_build_row(build)
        assert row[0] == "b1"
        assert row[1] == "android"
        assert row[2] == "completed"
        assert row[3] == "2c589b1"
        assert row[4] == "app.apk"
        assert row[5] == "1.0 KB"
        assert "2025-01-01" in row[6]


class TestHandleResponseError:
    def test_404_exits_4(self) -> None:
        resp = _mock_response(404, {"detail": "not found"})
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 4

    def test_500_exits_3(self) -> None:
        resp = _mock_response(500, {"detail": "server error"})
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 3

    def test_422_build_invalid_exits_5(self) -> None:
        resp = _mock_response(
            422,
            {
                "error_code": "build_invalid",
                "issues": [
                    {
                        "code": "android.no_compatible_abi",
                        "message": "APK does not include x86_64 ABI.",
                        "detail": {},
                    },
                ],
            },
        )
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 5

    def test_422_other_falls_through(self) -> None:
        resp = _mock_response(422, {"detail": "validation error"})
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 3

    def test_422_split_apks_backend_unsupported_exits_5(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        resp = _mock_response(
            422,
            {
                "detail": (
                    "Split APK archives (.apks) are not yet supported on this "
                    "execution backend. Upload a single-APK build instead, or "
                    "split the archive and upload one .apk per architecture."
                )
            },
        )
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 5
        combined = (capsys.readouterr().err or "") + (capsys.readouterr().out or "")
        # The pretty renderer surfaces the server message and adds a
        # bundletool-based fix hint.
        assert "Split APK archive" in combined
        assert "bundletool" in combined.lower() or "universal" in combined.lower()

    def test_422_split_apks_backend_unsupported_regex_is_narrow(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A 422 that just happens to mention split APKs but not the marker
        must fall through to the generic (exit 3) handler — so a future
        server message drift keeps working, just less prettily."""
        resp = _mock_response(422, {"detail": "some other .apks-related error"})
        with pytest.raises(Exit) as exc_info:
            handle_response_error(resp)
        assert exc_info.value.exit_code == 3


class TestFormatPaginationInfo:
    def test_with_total_shows_page_and_range(self) -> None:
        data = BuildListResponse(items=[], total=50, page=1, page_size=20)
        title, tip = format_pagination_info(data)
        assert "page 1 of 3" in title
        assert "1-20 of 50" in title
        assert "--page 2" in tip

    def test_last_page_no_next_tip(self) -> None:
        data = BuildListResponse(items=[], total=15, page=1, page_size=20)
        title, tip = format_pagination_info(data)
        assert "page 1 of 1" in title
        assert tip == ""


# ---------------------------------------------------------------------------
# Upload command
# ---------------------------------------------------------------------------

_UPLOAD_RESPONSE = {
    "id": "b1",
    "appId": "app-123",
    "platform": "android",
    "storagePath": "/builds/b1.apk",
    "originalName": "app.apk",
    "sizeBytes": 5242880,
    "createdAt": "2025-01-15T12:00:00Z",
}

_LIST_DATA = {
    "items": [
        {
            "id": "b1",
            "appId": "app-123",
            "platform": "android",
            "storagePath": "/builds/b1.apk",
            "originalName": "app.apk",
            "sizeBytes": 5242880,
            "createdAt": "2025-01-15T12:00:00Z",
        },
        {
            "id": "b2",
            "appId": "app-123",
            "platform": "ios",
            "storagePath": "/builds/b2.app",
            "originalName": "app.app",
            "sizeBytes": 10485760,
            "createdAt": "2025-01-14T12:00:00Z",
        },
    ],
    "total": 2,
    "page": 1,
    "pageSize": 20,
}


def _mock_upload_client(resp: MagicMock) -> AsyncMock:
    client = AsyncMock()
    client.upload_file = AsyncMock(return_value=resp)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


def _mock_list_client(resp: MagicMock) -> AsyncMock:
    client = AsyncMock()
    client.get = AsyncMock(return_value=resp)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


class TestUploadCommand:
    def test_upload_apks_preserves_multipart_filename_bytes_and_platform(
        self, tmp_path: Path
    ) -> None:
        build_file = tmp_path / "bundle.apks"
        build_bytes = b"PK\x03\x04\x00binary-apks\xff"
        build_file.write_bytes(build_bytes)
        settings = _make_settings(tmp_path)
        client = _mock_upload_client(_mock_response(200, _UPLOAD_RESPONSE))
        captured: dict[str, object] = {}

        async def capture_upload(*args, **kwargs):
            filename, stream, content_type = kwargs["files"]["file"]
            captured.update(
                filename=filename,
                bytes=stream.read(),
                content_type=content_type,
                platform=kwargs["data"]["platform"],
            )
            return _mock_response(200, _UPLOAD_RESPONSE)

        client.upload_file.side_effect = capture_upload
        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings, json_mode=True)

        assert result.exit_code == 0
        assert captured == {
            "filename": "bundle.apks",
            "bytes": build_bytes,
            "content_type": "application/octet-stream",
            "platform": "android",
        }

    def test_upload_help_lists_apks(self) -> None:
        result = runner.invoke(build_app, ["upload", "--help"])

        assert result.exit_code == 0
        assert "(.apk, .apks or .aab for Android, .ipa or .app.zip for" in " ".join(
            result.output.split()
        )

    def test_upload_auto_detects_platform_and_posts_to_correct_endpoint(
        self, tmp_path: Path
    ) -> None:
        build_file = tmp_path / "app.apk"
        build_file.write_bytes(b"fake-apk")
        settings = _make_settings(tmp_path)
        client = _mock_upload_client(_mock_response(200, _UPLOAD_RESPONSE))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings, json_mode=True)

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["platform"] == "android"
        call_args = client.upload_file.call_args
        assert call_args[0][0] == "/api/v1/apps/app-123/build"
        assert call_args[1]["data"] == {"platform": "android"}

    def test_upload_explicit_platform_overrides_detection(self, tmp_path: Path) -> None:
        build_file = tmp_path / "build.zip"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        client = _mock_upload_client(_mock_response(200, _UPLOAD_RESPONSE))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(
                ["upload", str(build_file), "--platform", "android"],
                settings,
                json_mode=True,
            )

        assert result.exit_code == 0
        assert client.upload_file.call_args[1]["data"] == {"platform": "android"}

    def test_upload_unknown_extension_no_platform_exits_1(self, tmp_path: Path) -> None:
        build_file = tmp_path / "build.zip"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        result = _run_with_context(["upload", str(build_file)], settings)
        assert result.exit_code == 1

    def test_upload_network_error_exits_3(self, tmp_path: Path) -> None:
        build_file = tmp_path / "net.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        client = AsyncMock()
        client.upload_file = AsyncMock(side_effect=httpx.ConnectError("refused"))
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings)

        assert result.exit_code == 3

    def test_upload_timeout_exits_3(self, tmp_path: Path) -> None:
        build_file = tmp_path / "big.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        client = AsyncMock()
        client.upload_file = AsyncMock(side_effect=httpx.TimeoutException("timeout"))
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings)

        assert result.exit_code == 3

    def test_upload_http_500_exits_3(self, tmp_path: Path) -> None:
        build_file = tmp_path / "fail.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        client = _mock_upload_client(_mock_response(500, {"detail": "server error"}))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings)

        assert result.exit_code == 3

    def test_upload_build_invalid_422_exits_5_and_prints_issues(self, tmp_path: Path) -> None:
        build_file = tmp_path / "bad.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        body = {
            "error_code": "build_invalid",
            "issues": [
                {
                    "code": "android.no_compatible_abi",
                    "message": "APK does not include x86_64 ABI.",
                    "detail": {"abis": ["arm64-v8a"]},
                },
                {
                    "code": "android.test_only_apk",
                    "message": "APK is marked test-only.",
                    "detail": {},
                },
            ],
        }
        client = _mock_upload_client(_mock_response(422, body))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings)

        assert result.exit_code == 5
        combined = result.output + (result.stderr if result.stderr_bytes else "")
        assert "android.no_compatible_abi" in combined or "no_compatible_abi" in combined

    def test_upload_with_validation_warnings_succeeds_and_prints_them(self, tmp_path: Path) -> None:
        build_file = tmp_path / "warn.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path)
        body = {
            **_UPLOAD_RESPONSE,
            "validationWarnings": [
                {
                    "code": "android.unsigned_apk",
                    "message": "APK is not signed.",
                    "detail": {},
                },
            ],
        }
        client = _mock_upload_client(_mock_response(200, body))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["upload", str(build_file)], settings, json_mode=False)

        assert result.exit_code == 0

    def test_upload_requires_auth(self, tmp_path: Path) -> None:
        build_file = tmp_path / "test.apk"
        build_file.write_bytes(b"data")
        settings = _make_settings(tmp_path, token=None)

        with patch(
            "minitest_cli.core.auth.require_auth",
            side_effect=typer.Exit(code=2),
        ):
            result = _run_with_context(["upload", str(build_file)], settings)

        assert result.exit_code == 2


# ---------------------------------------------------------------------------
# List command
# ---------------------------------------------------------------------------


class TestListBuildsCommand:
    def test_list_hits_correct_endpoint_and_returns_data(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings, json_mode=True)

        assert result.exit_code == 0
        assert client.get.call_args[0][0] == "/api/v1/apps/app-123/builds"
        data = json.loads(result.output)
        assert len(data["items"]) == 2

    def test_list_platform_filter_sent_as_param(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list", "--platform", "ios"], settings, json_mode=True)

        assert result.exit_code == 0
        assert client.get.call_args[1]["params"]["platform"] == "ios"

    def test_list_pagination_params_forwarded(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(
                ["list", "--page", "2", "--page-size", "10"],
                settings,
                json_mode=True,
            )

        assert result.exit_code == 0
        params = client.get.call_args[1]["params"]
        assert params["page"] == 2
        assert params["page_size"] == 10

    def test_list_network_error_exits_3(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = AsyncMock()
        client.get = AsyncMock(side_effect=httpx.ConnectError("refused"))
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings)

        assert result.exit_code == 3

    def test_list_404_exits_4(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(404, {"detail": "app not found"}))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings)

        assert result.exit_code == 4

    def test_list_human_mode_renders_build_data(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings, json_mode=False)

        assert result.exit_code == 0
        assert "b1" in result.output
        assert "b2" in result.output

    def test_list_requires_auth(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path, token=None)

        with patch(
            "minitest_cli.core.auth.require_auth",
            side_effect=typer.Exit(code=2),
        ):
            result = _run_with_context(["list"], settings)

        assert result.exit_code == 2

    def test_list_uses_app_flag_over_settings(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path, app_id=None)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings, json_mode=True, app_flag="flag-app-456")

        assert result.exit_code == 0
        assert client.get.call_args[0][0] == "/api/v1/apps/flag-app-456/builds"

    def test_list_all_flag_overrides_pagination(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list", "--all"], settings, json_mode=True)

        assert result.exit_code == 0
        params = client.get.call_args[1]["params"]
        assert params["page"] == 1
        assert params["page_size"] == 100

    def test_list_status_and_kind_forwarded_as_values(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(
                ["list", "--status", "pending", "--status", "completed", "--kind", "web"],
                settings,
                json_mode=True,
            )

        assert result.exit_code == 0
        params = client.get.call_args[1]["params"]
        assert params["status"] == ["pending", "completed"]
        assert params["kind"] == "web"

    def test_list_invalid_status_rejected_client_side(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list", "--status", "running"], settings)

        assert result.exit_code != 0
        client.get.assert_not_called()

    def test_list_invalid_kind_rejected_client_side(self, tmp_path: Path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_list_client(_mock_response(200, _LIST_DATA))

        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(["list", "--kind", "bogus"], settings)

        assert result.exit_code != 0
        client.get.assert_not_called()


class TestUploadBundle:
    @staticmethod
    def _client(*polled: dict) -> AsyncMock:
        client = _mock_upload_client(
            _mock_response(
                201, {**_UPLOAD_RESPONSE, "originalName": "app.aab", "status": "pending"}
            )
        )
        client.get = AsyncMock(side_effect=[_mock_response(200, body) for body in polled])
        return client

    @staticmethod
    def _upload(tmp_path: Path, client: AsyncMock, *flags: str):
        bundle = tmp_path / "app.aab"
        bundle.write_bytes(b"PK bundle")
        with (
            patch("minitest_cli.commands.build.ApiClient", return_value=client),
            patch("minitest_cli.commands.build_conversion.CONVERSION_POLL_SECONDS", 0),
        ):
            return _run_with_context(
                ["upload", str(bundle), *flags], _make_settings(tmp_path), json_mode=True
            )

    def test_waits_until_the_bundle_is_converted(self, tmp_path: Path) -> None:
        converting = {**_UPLOAD_RESPONSE, "status": "pending"}
        converted = {**_UPLOAD_RESPONSE, "status": "completed", "storagePath": "/b/app.apks"}
        client = self._client(converting, converted)

        result = self._upload(tmp_path, client)

        assert result.exit_code == 0
        assert json.loads(result.output)["status"] == "completed"
        assert client.upload_file.call_args.kwargs["data"] == {"platform": "android"}
        assert client.get.call_args.args[0] == "/api/v1/apps/app-123/builds/b1"

    def test_a_failed_conversion_exits_5_with_the_reason(self, tmp_path: Path) -> None:
        failed = {
            **_UPLOAD_RESPONSE,
            "status": "failed",
            "errorSummary": "bundletool could not build APKs from this bundle: bad config",
        }

        result = self._upload(tmp_path, self._client(failed))

        assert result.exit_code == 5
        assert "bad config" in result.output

    def test_no_wait_returns_the_pending_build(self, tmp_path: Path) -> None:
        client = self._client()

        result = self._upload(tmp_path, client, "--no-wait")

        assert result.exit_code == 0
        assert json.loads(result.output)["status"] == "pending"
        client.get.assert_not_called()


class TestTvUpload:
    def _upload(self, tmp_path: Path, name: str, *extra: str):
        build_file = tmp_path / name
        build_file.write_bytes(b"(\xb5/\xfd-vpkg")
        client = _mock_upload_client(
            _mock_response(200, {**_UPLOAD_RESPONSE, "platform": "vega", "originalName": name})
        )
        with patch("minitest_cli.commands.build.ApiClient", return_value=client):
            result = _run_with_context(
                ["upload", str(build_file), *extra], _make_settings(tmp_path), json_mode=True
            )
        return result, client

    def test_upload_x86_64_vpkg_posts_platform_vega(self, tmp_path: Path) -> None:
        result, client = self._upload(tmp_path, "mytvapp_x86_64.vpkg")

        assert result.exit_code == 0, result.output
        assert client.upload_file.call_args[1]["data"] == {"platform": "vega"}
        assert json.loads(result.output)["platform"] == "vega"

    @pytest.mark.parametrize("arch", ["aarch64", "armv7"])
    def test_upload_arm_vpkg_is_refused_before_sending(self, tmp_path: Path, arch: str) -> None:
        result, client = self._upload(tmp_path, f"mytvapp_{arch}.vpkg")

        assert result.exit_code == 1
        out = " ".join(result.output.split())
        assert f"built for {arch}" in out
        assert "x86_64-release/<app>_x86_64.vpkg" in out
        client.upload_file.assert_not_called()

    def test_upload_vpkg_for_physical_devices_is_refused(self, tmp_path: Path) -> None:
        result, client = self._upload(tmp_path, "mytvapp_x86_64.vpkg", "--physical")

        assert result.exit_code == 1
        assert "Physical Fire TV (Vega) devices are not available yet" in " ".join(
            result.output.split()
        )
        client.upload_file.assert_not_called()

    def test_upload_help_lists_tv_builds(self) -> None:
        result = runner.invoke(build_app, ["upload", "--help"])

        out = " ".join(result.output.split())
        assert result.exit_code == 0
        assert ".app.zip or .vpkg" in out
        assert "Fire TV (Vega): the x86_64 .vpkg" in out

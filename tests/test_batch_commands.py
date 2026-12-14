"""Tests for batch commands (list, get, cancel, delete)."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import typer
from typer.testing import CliRunner

from minitest_cli.commands.batch import app as batch_app
from minitest_cli.core.config import Settings

runner = CliRunner()


_BATCH_UUID = "99999999-8888-7777-6666-555555555555"
_RUN_UUID = "11111111-2222-3333-4444-555555555555"
_USER_STORY_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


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
        return runner.invoke(batch_app, args)
    finally:
        for p in patches:
            p.stop()


def _mock_response(status_code: int = 200, json_data: object = None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.text = json.dumps(json_data) if json_data else ""
    return resp


def _mock_client() -> AsyncMock:
    client = AsyncMock()
    client.get = AsyncMock()
    client.post = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


_IOS_TARGET_UUID = "d1d1d1d1-d1d1-d1d1-d1d1-d1d1d1d1d1d1"
_ANDROID_TARGET_UUID = "d2d2d2d2-d2d2-d2d2-d2d2-d2d2d2d2d2d2"

_BATCH_LIST_ITEM = {
    "id": _BATCH_UUID,
    "appId": "app-123",
    "tenantId": "tenant-1",
    "source": "api",
    "status": "completed",
    "commitSha": "abc1234567890",
    "tagName": "v1.0.0",
    "repoFullName": "minitap-ai/demo-app",
    "appVersion": "1.0.0",
    "buildNumber": "42",
    "userStoryTypes": ["login"],
    "userStoryTypesBreakdown": [
        {"type": "login", "passed": 1, "warnings": 0, "criticals": 0, "total": 1},
    ],
    "triggeredByUserId": None,
    "startedAt": None,
    "finishedAt": None,
    "createdAt": "2025-06-01T10:00:00Z",
    "targets": [
        {
            "id": _IOS_TARGET_UUID,
            "platform": "ios",
            "buildId": None,
            "buildName": "Demo iOS 1.0.0",
            "url": None,
            "browser": None,
            "viewport": None,
            "label": "iOS",
            "counters": {
                "status": "passed",
                "headlineStatus": "passed",
                "criticals": 0,
                "warnings": 0,
                "skipped": 0,
                "passed": 1,
            },
        },
    ],
    "headlineStatus": "passed",
    "githubContext": None,
}

_BATCH_LIST_RESPONSE = {
    "items": [_BATCH_LIST_ITEM],
    "total": 1,
    "page": 1,
    "pageSize": 20,
}

_BATCH_RESPONSE = {
    "id": _BATCH_UUID,
    "appId": "app-123",
    "tenantId": "tenant-1",
    "source": "api",
    "status": "running",
    "commitSha": None,
    "tagName": None,
    "triggeredByUserId": None,
    "startedAt": None,
    "finishedAt": None,
    "createdAt": "2025-06-01T10:00:00Z",
    "targets": [
        {
            "id": _IOS_TARGET_UUID,
            "platform": "ios",
            "buildId": None,
            "buildName": None,
            "url": None,
            "browser": None,
            "viewport": None,
            "label": "iOS",
            "counters": {
                "status": None,
                "headlineStatus": "running",
                "criticals": 0,
                "warnings": 0,
                "skipped": 0,
                "passed": 0,
                "running": 1,
            },
        },
        {
            "id": _ANDROID_TARGET_UUID,
            "platform": "android",
            "buildId": None,
            "buildName": None,
            "url": None,
            "browser": None,
            "viewport": None,
            "label": "Android",
            "counters": {
                "status": None,
                "headlineStatus": "running",
                "criticals": 0,
                "warnings": 0,
                "skipped": 0,
                "passed": 0,
                "running": 1,
            },
        },
    ],
    "headlineStatus": "running",
    "githubContext": None,
    "storyRuns": [
        {
            "id": _RUN_UUID,
            "userStoryId": _USER_STORY_UUID,
            "userStoryName": "Login Story",
            "tenantId": "tenant-1",
            "platforms": [
                {
                    "platform": "ios",
                    "buildId": None,
                    "executionState": "pending",
                    "verdict": None,
                    "status": None,
                },
                {
                    "platform": "android",
                    "buildId": None,
                    "executionState": "pending",
                    "verdict": None,
                    "status": None,
                },
            ],
            "createdAt": "2025-06-01T10:00:00Z",
            "results": [],
        }
    ],
}

_CANCELLED_BATCH = {**_BATCH_RESPONSE, "status": "cancelled"}


def _get_routes(batch: dict, snapshot: dict | None = None) -> AsyncMock:
    """Serve the batch, and its snapshot when given (404 like a backend without one)."""

    async def get(path: str, **_: object) -> MagicMock:
        if path.endswith("/snapshot"):
            return _mock_response(200, snapshot) if snapshot else _mock_response(404, {})
        return _mock_response(200, batch)

    return AsyncMock(side_effect=get)


class TestListBatchesCommand:
    def test_list_returns_table(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(return_value=_mock_response(200, _BATCH_LIST_RESPONSE))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings)

        assert result.exit_code == 0
        assert _BATCH_UUID[:8] in result.output
        # The runs list renders per-target labels (replaces the old story-run count).
        assert "iOS" in result.output
        assert client.get.call_args[0][0] == "/api/v1/apps/app-123/batches"

    def test_list_json_mode(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(return_value=_mock_response(200, _BATCH_LIST_RESPONSE))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings, json_mode=True)

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["total"] == 1
        item = data["items"][0]
        assert item["id"] == _BATCH_UUID
        # New target-centric shape round-trips through the model (by_alias).
        assert item["targets"][0]["label"] == "iOS"
        assert item["targets"][0]["platform"] == "ios"
        assert item["headlineStatus"] == "passed"
        assert item["repoFullName"] == "minitap-ai/demo-app"
        assert item["userStoryTypesBreakdown"][0]["type"] == "login"
        # Legacy per-platform fields are gone from the wire shape.
        assert "ios" not in item
        assert "android" not in item
        assert "storyRuns" not in item

    def test_list_forwards_filters(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(return_value=_mock_response(200, _BATCH_LIST_RESPONSE))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(
                [
                    "list",
                    "--status",
                    "running",
                    "--commit-sha",
                    "abcd1234",
                    "--search",
                    "login",
                ],
                settings,
            )

        assert result.exit_code == 0
        params = client.get.call_args[1]["params"]
        assert params["status"] == ["running"]
        assert params["commit_sha"] == "abcd1234"
        assert params["search"] == "login"

    def test_list_all_bumps_page_size(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(return_value=_mock_response(200, _BATCH_LIST_RESPONSE))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["list", "--all"], settings)

        assert result.exit_code == 0
        params = client.get.call_args[1]["params"]
        assert params["page"] == 1
        assert params["page_size"] == 100

    def test_list_network_error_exits_3(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(side_effect=httpx.ConnectError("refused"))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["list"], settings)

        assert result.exit_code == 3


class TestGetBatchCommand:
    def test_get_renders_batch_and_runs(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = _get_routes(_BATCH_RESPONSE)

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["get", _BATCH_UUID], settings)

        assert result.exit_code == 0
        assert _BATCH_UUID in result.output  # full UUID appears in header line
        assert _RUN_UUID[:8] in result.output
        # Per-target table renders both lanes' labels.
        assert "iOS" in result.output
        assert "Android" in result.output
        assert client.get.call_args_list[0][0][0] == f"/api/v1/apps/app-123/batches/{_BATCH_UUID}"

    def test_get_renders_web_target_label(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        web_target = {
            "id": _IOS_TARGET_UUID,
            "platform": "web",
            "buildId": None,
            "buildName": None,
            "url": "https://example.com",
            "browser": "chrome",
            "viewport": "mobile",
            "label": "Chrome · Mobile",
            "counters": {
                "status": None,
                "headlineStatus": "running",
                "criticals": 0,
                "warnings": 0,
                "skipped": 0,
                "passed": 0,
                "running": 1,
            },
        }
        batch = {**_BATCH_RESPONSE, "targets": [web_target]}
        client = _mock_client()
        client.get = _get_routes(batch)

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["get", _BATCH_UUID], settings)

        assert result.exit_code == 0
        assert "Chrome · Mobile" in result.output

    def test_get_json_mode(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = _get_routes(_BATCH_RESPONSE)

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["get", _BATCH_UUID], settings, json_mode=True)

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == _BATCH_UUID
        assert data["status"] == "running"
        assert data["headlineStatus"] == "running"
        assert [t["label"] for t in data["targets"]] == ["iOS", "Android"]
        assert "ios" not in data
        assert "android" not in data

    def test_get_rejects_invalid_uuid(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        result = _run_with_context(["get", "not-a-uuid"], settings)
        assert result.exit_code == 1

    def test_get_not_found_exits_4(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.get = AsyncMock(return_value=_mock_response(404, {"detail": "Batch not found"}))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["get", "deadbeef-dead-beef-dead-beefdeadbeef"], settings)

        assert result.exit_code == 4


class TestCancelBatchCommand:
    def test_cancel_posts_to_cancel_endpoint(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.post = AsyncMock(return_value=_mock_response(200, _CANCELLED_BATCH))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["cancel", _BATCH_UUID], settings)

        assert result.exit_code == 0
        assert client.post.call_args[0][0] == f"/api/v1/apps/app-123/batches/{_BATCH_UUID}/cancel"
        assert _BATCH_UUID in result.output

    def test_cancel_json_output(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.post = AsyncMock(return_value=_mock_response(200, _CANCELLED_BATCH))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["cancel", _BATCH_UUID], settings, json_mode=True)

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "cancelled"
        assert data["id"] == _BATCH_UUID

    def test_cancel_rejects_invalid_uuid(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        result = _run_with_context(["cancel", "not-a-uuid"], settings)
        assert result.exit_code == 1

    def test_cancel_not_found_exits_4(self, tmp_path) -> None:
        settings = _make_settings(tmp_path)
        client = _mock_client()
        client.post = AsyncMock(return_value=_mock_response(404, {"detail": "Batch not found"}))

        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            result = _run_with_context(["cancel", "deadbeef-dead-beef-dead-beefdeadbeef"], settings)

        assert result.exit_code == 4

    def test_cancel_requires_auth(self, tmp_path) -> None:
        settings = _make_settings(tmp_path, token=None)

        with patch(
            "minitest_cli.core.auth.require_auth",
            side_effect=typer.Exit(code=2),
        ):
            result = _run_with_context(["cancel", _BATCH_UUID], settings)

        assert result.exit_code == 2


_OTHER_BATCH_UUID = "99999999-8888-7777-6666-444444444444"
_THIRD_BATCH_UUID = "99999999-8888-7777-6666-333333333333"


class TestDeleteBatchCommand:
    def _delete(self, tmp_path, responses, args, *, json_mode=False):
        client = _mock_client()
        client.delete = AsyncMock(side_effect=responses)
        with patch("minitest_cli.commands.batch_delete.ApiClient", return_value=client):
            result = _run_with_context(
                ["delete", *args], _make_settings(tmp_path), json_mode=json_mode
            )
        return result, client

    def test_delete_refuses_without_yes(self, tmp_path) -> None:
        result, client = self._delete(tmp_path, [], [_BATCH_UUID])

        assert result.exit_code == 1
        assert "--yes" in result.output
        client.delete.assert_not_called()

    def test_delete_targets_each_run_once(self, tmp_path) -> None:
        result, client = self._delete(
            tmp_path,
            [_mock_response(204), _mock_response(204)],
            [_BATCH_UUID, _OTHER_BATCH_UUID, _BATCH_UUID, "--yes"],
        )

        assert result.exit_code == 0
        assert [call.args[0] for call in client.delete.call_args_list] == [
            f"/api/v1/apps/app-123/batches/{_BATCH_UUID}",
            f"/api/v1/apps/app-123/batches/{_OTHER_BATCH_UUID}",
        ]
        assert _OTHER_BATCH_UUID in result.output

    def test_delete_keeps_going_past_a_refused_run_and_exits_non_zero(self, tmp_path) -> None:
        result, client = self._delete(
            tmp_path,
            [
                _mock_response(409, {"detail": "Run has not finished."}),
                httpx.ConnectError("offline"),
                _mock_response(204),
            ],
            [_BATCH_UUID, _OTHER_BATCH_UUID, _THIRD_BATCH_UUID, "--yes"],
            json_mode=True,
        )

        assert result.exit_code == 3
        assert client.delete.await_count == 3
        results = json.loads(result.stdout)["results"]
        assert [(r["id"], r["deleted"]) for r in results] == [
            (_BATCH_UUID, False),
            (_OTHER_BATCH_UUID, False),
            (_THIRD_BATCH_UUID, True),
        ]
        assert results[0]["error"] == "Run has not finished."
        assert results[0]["status"] == 409

    def test_delete_of_only_unknown_runs_exits_4(self, tmp_path) -> None:
        result, _ = self._delete(
            tmp_path, [_mock_response(404, {"detail": "Batch not found"})], [_BATCH_UUID, "--yes"]
        )

        assert result.exit_code == 4
        assert "Batch not found" in result.output

    def test_delete_rejects_an_invalid_id_before_deleting_anything(self, tmp_path) -> None:
        result, client = self._delete(tmp_path, [], [_BATCH_UUID, "not-a-uuid", "--yes"])

        assert result.exit_code == 1
        client.delete.assert_not_called()

    def test_delete_never_promises_an_undo(self, tmp_path) -> None:
        result, _ = self._delete(tmp_path, [_mock_response(204)], [_BATCH_UUID, "--yes"])

        assert not any(word in result.output.lower() for word in ("undo", "restore"))


_IOS_SRP = "e1e1e1e1-e1e1-e1e1-e1e1-e1e1e1e1e1e1"
_ANDROID_SRP = "e2e2e2e2-e2e2-e2e2-e2e2-e2e2e2e2e2e2"
_MEASURED_BATCH = {
    **_BATCH_RESPONSE,
    "storyRuns": [
        {
            **_BATCH_RESPONSE["storyRuns"][0],
            "platforms": [
                {"platform": "ios", "srpId": _IOS_SRP, "executionState": "completed"},
                {"platform": "android", "srpId": _ANDROID_SRP, "executionState": "completed"},
            ],
        }
    ],
}


def _snapshot(ios: int | None, android: int | None) -> dict:
    def target(target_id: str, srp_id: str, count: int | None) -> dict:
        srp = {"srpId": srp_id, "storyRunId": _RUN_UUID, "perfWarningCount": count}
        return {"batchTargetId": target_id, "perfWarningCount": count, "srps": [srp]}

    return {
        "status": "completed",
        "targets": [
            target(_IOS_TARGET_UUID, _IOS_SRP, ios),
            target(_ANDROID_TARGET_UUID, _ANDROID_SRP, android),
        ],
    }


class TestGetBatchPerformanceWarnings:
    def _get(self, tmp_path, snapshot: dict, json_mode: bool = False):
        client = _mock_client()
        client.get = _get_routes(_MEASURED_BATCH, snapshot)
        with patch("minitest_cli.commands.batch.ApiClient", return_value=client):
            return _run_with_context(["get", _BATCH_UUID], _make_settings(tmp_path), json_mode)

    def test_get_shows_warning_count_per_target_and_scenario_run(self, tmp_path) -> None:
        result = self._get(tmp_path, _snapshot(ios=0, android=3))

        assert result.exit_code == 0
        assert "Performance warnings (never change the verdict):" in result.output
        assert "Android phone: 3 performance warnings" in result.output
        assert "iPhone: 0 performance warnings" in result.output
        assert "Perf warnings" in result.output

    def test_get_json_sets_count_on_targets_and_platforms(self, tmp_path) -> None:
        result = self._get(tmp_path, _snapshot(ios=0, android=3), json_mode=True)

        data = json.loads(result.output)
        assert [t["perfWarningCount"] for t in data["targets"]] == [0, 3]
        platforms = data["storyRuns"][0]["platforms"]
        assert [p["perfWarningCount"] for p in platforms] == [0, 3]

    def test_get_says_nothing_when_performance_is_not_monitored(self, tmp_path) -> None:
        human = self._get(tmp_path, _snapshot(ios=None, android=None))
        data = json.loads(self._get(tmp_path, _snapshot(None, None), json_mode=True).output)

        assert "erformance" not in human.output
        assert "Perf warnings" not in human.output
        assert "perfWarningCount" not in data["targets"][0]

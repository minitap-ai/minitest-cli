"""scenario capabilities, and --capability on scenario create and update."""

import json
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

import httpx
import typer
from typer.testing import CliRunner

from minitest_cli.commands.user_story import app as user_story_app
from minitest_cli.core.config import Settings

runner = CliRunner()


def _settings(tmp_path) -> Settings:
    return Settings(
        config_dir=tmp_path,
        token="test-token",
        app_id="app-123",
        supabase_url="https://test.supabase.co",
        supabase_publishable_key="test-publishable-key",
    )


_UNKNOWN_CAPABILITY = {
    "error": "validation_error",
    "message": "Request validation failed",
    "detail": [
        {
            "type": "value_error",
            "loc": ["body", "capabilities"],
            "msg": "Value error, Unknown capabilities: telepathy",
        }
    ],
}


class _Server:
    """A scenario whose criteria keep the capabilities PUT on them."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.story: dict[str, Any] = {
            "id": "story-1",
            "acceptanceCriteria": [
                {"criterionId": "crit-1", "content": "The word shows", "capabilities": []},
                {"criterionId": "crit-2", "content": "The word is spoken", "capabilities": []},
            ],
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "PUT":
            capabilities = json.loads(request.content)["capabilities"]
            if "telepathy" in capabilities:
                return httpx.Response(422, json=_UNKNOWN_CAPABILITY)
            criterion_id = request.url.path.split("/")[-2]
            for criterion in self.story["acceptanceCriteria"]:
                if criterion["criterionId"] == criterion_id:
                    criterion["capabilities"] = json.loads(request.content)["capabilities"]
            return httpx.Response(204)
        return httpx.Response(201 if request.method == "POST" else 200, json=self.story)

    def puts(self) -> list[tuple[str, dict]]:
        return [(r.url.path, json.loads(r.content)) for r in self.requests if r.method == "PUT"]


@contextmanager
def _server():
    server = _Server()
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(server.handler)
    with patch(
        "minitest_cli.api.client.httpx.AsyncClient",
        side_effect=lambda **kwargs: async_client(**kwargs, transport=transport),
    ):
        yield server


def _invoke(args: list[str], settings: Settings, *, json_mode: bool = False):
    with (
        patch.object(typer.Context, "settings", settings, create=True),
        patch.object(typer.Context, "json_mode", json_mode, create=True),
        patch.object(typer.Context, "app_flag", None, create=True),
    ):
        return runner.invoke(user_story_app, args)


class TestCapabilitiesCommand:
    def test_an_index_sets_that_criterion_of_the_live_scenario(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                ["capabilities", "story-1", "2", "media-audio", "camera"], _settings(tmp_path)
            )

        assert result.exit_code == 0, result.output
        assert server.puts() == [
            (
                "/api/v1/apps/app-123/criteria/crit-2/capabilities",
                {"capabilities": ["media-audio", "camera"]},
            )
        ]

    def test_clear_on_a_draft_criterion_id_does_not_read_the_scenario(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                ["capabilities", "story-1", "draft-crit", "--clear"], _settings(tmp_path)
            )

        assert result.exit_code == 0, result.output
        assert [r.method for r in server.requests] == ["PUT"]
        assert server.puts() == [
            ("/api/v1/apps/app-123/criteria/draft-crit/capabilities", {"capabilities": []})
        ]

    def test_neither_ids_nor_clear_changes_nothing(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(["capabilities", "story-1", "2"], _settings(tmp_path))

        assert result.exit_code == 1
        assert server.requests == []


class TestCapabilityFlag:
    def test_create_round_trips_the_capabilities_of_its_criteria(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                [
                    "create",
                    "--name",
                    "Hear the word",
                    "--criteria",
                    "The word shows",
                    "--criteria",
                    "The word is spoken",
                    "--capability",
                    "2:media-audio",
                    "--capability",
                    "2:microphone-input",
                ],
                _settings(tmp_path),
                json_mode=True,
            )

        assert result.exit_code == 0, result.output
        assert server.puts() == [
            (
                "/api/v1/apps/app-123/criteria/crit-2/capabilities",
                {"capabilities": ["media-audio", "microphone-input"]},
            )
        ]
        body = json.loads(result.output)
        assert [c["capabilities"] for c in body["acceptanceCriteria"]] == [
            [],
            ["media-audio", "microphone-input"],
        ]

    def test_update_sets_them_on_the_updated_scenario(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                ["update", "story-1", "--name", "Hear it", "--capability", "crit-1:camera"],
                _settings(tmp_path),
            )

        assert result.exit_code == 0, result.output
        assert server.puts() == [
            ("/api/v1/apps/app-123/criteria/crit-1/capabilities", {"capabilities": ["camera"]})
        ]

    def test_a_malformed_flag_sends_nothing(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                ["create", "--name", "Hear", "--capability", "media-audio"], _settings(tmp_path)
            )

        assert result.exit_code == 1
        assert server.requests == []


class TestCapabilityFixes:
    def test_an_unknown_capability_is_named(self, tmp_path) -> None:
        with _server():
            result = _invoke(
                ["capabilities", "story-1", "crit-1", "telepathy"], _settings(tmp_path)
            )

        assert result.exit_code != 0
        assert "capabilities: Unknown capabilities: telepathy" in result.output

    def test_update_with_only_capability_sets_them_without_patching(self, tmp_path) -> None:
        with _server() as server:
            result = _invoke(
                ["update", "story-1", "--capability", "2:media-audio"], _settings(tmp_path)
            )

        assert result.exit_code == 0, result.output
        assert "PATCH" not in [r.method for r in server.requests]
        assert server.puts() == [
            ("/api/v1/apps/app-123/criteria/crit-2/capabilities", {"capabilities": ["media-audio"]})
        ]

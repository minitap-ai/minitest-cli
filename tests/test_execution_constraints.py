"""Physical-only and phone-model limits on scenarios and tags, against a fake API."""

import json
from typing import Any

import httpx
from click import unstyle
from typer.testing import CliRunner

from minitest_cli.commands import tags, user_story
from tests._commit_transport import cli_context, make_settings, routed

runner = CliRunner()

APP = "a0d9820f-5136-4f70-b46b-e5966f56bfb5"
STORIES = f"/api/v1/apps/{APP}/user-stories"
TAGS = f"/api/v1/apps/{APP}/tags"
FIELDS = ("allowedBackends", "allowedModels")
WORKSPACE_MODELS = {"iPhone 13", "iPhone 15"}


def _source(item: dict[str, Any], tag: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "tagId": tag and tag["id"],
        "tagName": tag and tag["name"],
        **{field: item.get(field) for field in FIELDS},
    }


def _intersect(values: list[list[str] | None]) -> list[str] | None:
    sets = [set(v) for v in values if v is not None]
    return sorted(set.intersection(*sets)) if sets else None


class FakeApi:
    """Stores scenarios and tags like testing-service and resolves effective limits."""

    def __init__(self) -> None:
        self.tags: dict[str, dict[str, Any]] = {
            "tag-news": {"id": "tag-news", "name": "News", "color": "gray", "scenarioCount": 1}
        }
        self.stories: dict[str, dict[str, Any]] = {}
        self.bodies: list[dict[str, Any]] = []

    def _detail(self, story: dict[str, Any]) -> dict[str, Any]:
        limiting = [_source(story, None)] if any(story.get(f) for f in FIELDS) else []
        for ref in story.get("tags", []):
            tag = self.tags[ref["id"]]
            if any(tag.get(f) for f in FIELDS):
                limiting.append(_source(tag, tag))
        effective: dict[str, Any] | None = None
        if limiting:
            effective = {f: _intersect([s[f] for s in limiting]) for f in FIELDS}
            effective["sources"] = limiting
            effective["unavailable"] = "conflict" if effective["allowedModels"] == [] else None
        return {**story, "effectiveExecutionConstraints": effective}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else {}
        if method in ("POST", "PATCH"):
            self.bodies.append(body)
            unknown = set(body.get("allowedModels") or []) - WORKSPACE_MODELS
            if unknown:
                detail = f"No phone of this model in your workspace: {', '.join(sorted(unknown))}"
                return httpx.Response(422, json={"detail": detail})
        if path == TAGS:
            return httpx.Response(200, json=list(self.tags.values()))
        if path.startswith(f"{TAGS}/"):
            tag = self.tags[path.rsplit("/", 1)[-1]]
            tag.update(body)
            return httpx.Response(200, json=tag)
        if path == STORIES and method == "POST":
            story = {"id": f"story-{len(self.stories) + 1}", "appId": APP, "tags": [], **body}
            self.stories[story["id"]] = story
            return httpx.Response(201, json=self._detail(story))
        if path == STORIES:
            items = list(self.stories.values())
            return httpx.Response(200, json={"items": items, "total": len(items), "page": 1,
                                             "pageSize": 20})  # fmt: skip
        story = self.stories[path.rsplit("/", 1)[-1]]
        story.update(body)
        return httpx.Response(200, json=self._detail(story))


def _invoke(tmp_path, api: FakeApi, typer_app, args: list[str], *, json_mode: bool = False):
    with cli_context(make_settings(tmp_path), json_mode=json_mode), routed(api):
        result = runner.invoke(typer_app, args, env={"COLUMNS": "200"})
    return result, unstyle(result.output)


class TestScenarioConstraints:
    def test_create_limited_to_a_model_shows_in_get_and_list(self, tmp_path):
        api = FakeApi()

        result, out = _invoke(
            tmp_path, api, user_story.app,
            ["create", "--name", "Read", "--physical-only", "--model", "iPhone 13"],
        )  # fmt: skip
        _invoke(tmp_path, api, user_story.app, ["create", "--name", "Browse"])

        assert result.exit_code == 0, out
        assert api.bodies[0] == {
            "name": "Read",
            "allowedBackends": ["physical"],
            "allowedModels": ["iPhone 13"],
        }
        assert "Runs on: iPhone 13" in out
        assert api.bodies[1] == {"name": "Browse"}
        _, shown = _invoke(tmp_path, api, user_story.app, ["get", "story-1"])
        assert "from scenario: iPhone 13" in shown
        _, listed = _invoke(tmp_path, api, user_story.app, ["list"])
        read_row, browse_row = [line for line in listed.splitlines() if "story-" in line]
        assert "Runs on" in listed
        assert "iPhone 13" in read_row and "iPhone" not in browse_row

    def test_get_names_the_tag_that_limits_it_and_why_nothing_can_run_it(self, tmp_path):
        api = FakeApi()
        api.tags["tag-news"]["allowedModels"] = ["iPhone 15"]
        api.stories["story-1"] = {"id": "story-1", "name": "Read", "tags": [{"id": "tag-news"}],
                                  "allowedModels": ["iPhone 13"]}  # fmt: skip

        _, shown = _invoke(tmp_path, api, user_story.app, ["get", "story-1"])

        assert "Runs on: no phone model" in shown
        assert "from scenario: iPhone 13" in shown
        assert "from tag News: iPhone 15" in shown
        assert "its settings share no target" in shown

    def test_update_clears_limits_and_leaves_them_alone_when_omitted(self, tmp_path):
        api = FakeApi()
        _invoke(tmp_path, api, user_story.app, ["create", "--name", "Read", "--model", "iPhone 13"])

        _invoke(tmp_path, api, user_story.app, ["update", "story-1", "--name", "Read more"])
        assert api.bodies[-1] == {"name": "Read more"}

        result, out = _invoke(
            tmp_path, api, user_story.app, ["update", "story-1", "--any-device", "--clear-models"]
        )

        assert result.exit_code == 0, out
        assert api.bodies[-1] == {"allowedBackends": None, "allowedModels": None}
        assert "Runs on: any device" in out

    def test_model_with_any_device_is_refused_before_any_request(self, tmp_path):
        api = FakeApi()

        result, out = _invoke(
            tmp_path, api, user_story.app,
            ["create", "--name", "Read", "--any-device", "--model", "iPhone 13"],
        )  # fmt: skip

        assert result.exit_code == 1
        assert "drop --any-device" in out
        assert api.bodies == []

    def test_unknown_model_surfaces_the_server_error(self, tmp_path):
        api = FakeApi()

        result, out = _invoke(
            tmp_path, api, user_story.app, ["create", "--name", "Read", "--model", "iPhone 99"]
        )

        assert result.exit_code != 0
        assert "No phone of this model in your workspace: iPhone 99" in out
        assert api.stories == {}


class TestTagConstraints:
    def test_update_tag_to_physical_only_shows_in_list(self, tmp_path):
        api = FakeApi()

        result, out = _invoke(tmp_path, api, tags.app, ["update", "News", "--physical-only"])

        assert result.exit_code == 0, out
        assert api.bodies == [{"allowedBackends": ["physical"]}]
        assert "Runs on: physical only" in out
        _, listed = _invoke(tmp_path, api, tags.app, ["list"])
        assert "Runs on" in listed
        assert "physical" in next(line for line in listed.splitlines() if "News" in line)

    def test_update_tag_sets_then_clears_models(self, tmp_path):
        api = FakeApi()

        _invoke(tmp_path, api, tags.app, ["update", "News", "--model", "iPhone 15"])
        result, out = _invoke(tmp_path, api, tags.app, ["update", "News", "--clear-models"])

        assert result.exit_code == 0, out
        assert api.bodies == [{"allowedModels": ["iPhone 15"]}, {"allowedModels": None}]
        assert "Runs on: any device" in out

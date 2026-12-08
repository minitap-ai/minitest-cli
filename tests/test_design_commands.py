"""Design criteria from the CLI: `df design`, `design frames` and `run design` over a fake API."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from typer.testing import CliRunner

from minitest_cli.core.config import Settings
from minitest_cli.main import app

APP_ID = "aaaaaaaa-0000-0000-0000-000000000001"
TENANT_ID = "tttttttt-0000-0000-0000-000000000001"
DRAFT_ID = "dddddddd-0000-0000-0000-000000000001"
STORY_ID = "55555555-0000-0000-0000-000000000001"
RUN_ID = "77777777-0000-0000-0000-000000000001"
FILE_KEY = "aLlkScWieuFDpdmg7xbSOO"
LINK = f"https://www.figma.com/design/{FILE_KEY}/QA?node-id=1-37"
FIGMA = f"/api/v1/apps/{APP_ID}/design-sources/figma"
APPLY = f"/api/v1/apps/{APP_ID}/draft-features/{DRAFT_ID}/apply"
CART = {"nodeId": "1:37", "name": "Your cart 1", "page": "Page 1", "sectionPath": []}
LOCK = {"nodeId": "1:21", "name": "Bike lock 1", "page": "Page 1", "sectionPath": []}
FILE = {"fileKey": FILE_KEY, "fileName": "QA", "version": "42"}

Reply = httpx.Response | Callable[[httpx.Request], httpx.Response]


def refusal(status: int, error: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "message": message})


@dataclass
class Api:
    routes: dict[str, Reply] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.routes.setdefault(
            f"POST {FIGMA}/resolve", httpx.Response(200, json={**FILE, "frame": CART})
        )
        self.routes.setdefault(
            f"GET {FIGMA}/files/{FILE_KEY}/frames",
            httpx.Response(200, json={**FILE, "frames": [LOCK, CART]}),
        )
        self.routes.setdefault(
            f"POST {APPLY}",
            httpx.Response(
                200,
                json={
                    "draftFeatureId": DRAFT_ID,
                    "created": {},
                    "touchedStoryIds": [],
                    "mainRev": 3,
                },
            ),
        )
        self.routes.setdefault(
            "GET /api/v1/apps",
            httpx.Response(
                200, json={"apps": [{"id": APP_ID, "name": "Shop", "tenantId": TENANT_ID}]}
            ),
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.routes.get(f"{request.method} {request.url.path}")
        if reply is None:
            return httpx.Response(404, json={"detail": "no such route in the fake"})
        return reply(request) if callable(reply) else reply

    def applied(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests if r.url.path == APPLY]


def invoke(api: Api, args: list[str]):
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(api.handle)
    settings = Settings(token="test-token", app_id=APP_ID, webapp_url="https://app.test")
    with (
        patch("minitest_cli.main.get_settings", return_value=settings),
        patch("minitest_cli.main.check_for_updates"),
        patch(
            "minitest_cli.api.client.httpx.AsyncClient",
            side_effect=lambda **kwargs: async_client(**kwargs, transport=transport),
        ),
    ):
        return CliRunner().invoke(app, args)


def text(result) -> str:
    return " ".join((result.output + (result.stderr if result.stderr_bytes else "")).split())


class TestDfDesign:
    def test_a_frame_link_becomes_a_design_criterion_of_the_scenario(self) -> None:
        api = Api()

        result = invoke(api, ["df", "design", DRAFT_ID, "--scenario", STORY_ID, "--design", LINK])

        assert result.exit_code == 0, text(result)
        (body,) = api.applied()
        assert body["ops"] == [
            {
                "op": "criterion.create",
                "storyRef": STORY_ID,
                "design": {
                    "strictness": "layout_copy",
                    "source": {
                        "type": "figma",
                        "fileKey": FILE_KEY,
                        "nodeId": "1:37",
                        "frameName": "Your cart 1",
                        "page": "Page 1",
                        "versionId": None,
                    },
                    "platformSources": {},
                },
            }
        ]
        assert "Your cart 1" in text(result)

    def test_pin_and_strictness_and_a_platform_design_reach_the_edit(self) -> None:
        api = Api()
        criterion = "cccccccc-0000-0000-0000-000000000001"

        result = invoke(
            api,
            ["df", "design", DRAFT_ID, "--criterion", criterion, "--design", LINK]
            + ["--match", "layout_copy_style", "--pin", "--ios", LINK],
        )

        assert result.exit_code == 0, text(result)
        (op,) = api.applied()[0]["ops"]
        assert (op["op"], op["criterionId"]) == ("criterion.edit", criterion)
        assert op["design"]["strictness"] == "layout_copy_style"
        assert op["design"]["source"]["versionId"] == "42"
        assert op["design"]["platformSources"]["ios"]["nodeId"] == "1:37"

    def test_an_image_is_uploaded_as_the_design_reference(self, tmp_path: Path) -> None:
        image = tmp_path / "cart.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nfake")
        api = Api()
        api.routes[f"POST /api/v1/apps/{APP_ID}/test-files"] = httpx.Response(
            201, json={"id": "f1"}
        )

        result = invoke(
            api, ["df", "design", DRAFT_ID, "--scenario", STORY_ID, "--design", str(image)]
        )

        assert result.exit_code == 0, text(result)
        upload = next(r for r in api.requests if r.url.path.endswith("/test-files"))
        assert b'name="purpose"\r\n\r\ndesign_reference' in upload.content
        source = api.applied()[0]["ops"][0]["design"]["source"]
        assert source == {"type": "upload", "testFileId": "f1"}

    @pytest.mark.parametrize(
        ("reply", "exit_code", "expected"),
        [
            (
                refusal(424, "figma_not_connected", "Figma is not connected on this workspace"),
                1,
                [
                    f"https://app.test/t/{TENANT_ID}/settings/integrations",
                    "current_user:read, file_content:read and file_metadata:read",
                ],
            ),
            (
                refusal(
                    424, "figma_token_expired", "Figma token expired, revoked or missing a scope."
                ),
                1,
                ["Reconnect Figma", "file_metadata:read"],
            ),
            (
                refusal(424, "figma_no_access", "This Figma token has no access to the file"),
                1,
                ["Share the file with that account"],
            ),
            (
                refusal(404, "figma_file_not_found", "Figma file not found"),
                4,
                ["share the file with that account"],
            ),
            (
                refusal(422, "figma_not_a_frame", "This link points to a canvas, not a frame."),
                1,
                ["Bike lock 1 (page Page 1): https://www.figma.com/design/", "node-id=1-21"],
            ),
            (
                refusal(
                    404,
                    "design_criteria_disabled",
                    "Design criteria are not enabled for this workspace.",
                ),
                1,
                ["not enabled for this workspace", "Ask Minitap to enable design criteria"],
            ),
            (
                refusal(502, "figma_unavailable", "Request to /api/v1/internal/figma failed"),
                3,
                ["Error: Figma could not be reached. Fix: Retry in a minute."],
            ),
        ],
    )
    def test_a_figma_refusal_says_how_to_fix_it_and_writes_nothing(
        self, reply: httpx.Response, exit_code: int, expected: list[str]
    ) -> None:
        api = Api(routes={f"POST {FIGMA}/resolve": reply})

        result = invoke(api, ["df", "design", DRAFT_ID, "--scenario", STORY_ID, "--design", LINK])

        assert result.exit_code == exit_code
        for snippet in expected:
            assert snippet in text(result)
        assert api.applied() == []

    def test_a_link_to_the_whole_file_lists_its_frames(self) -> None:
        api = Api(
            routes={f"POST {FIGMA}/resolve": httpx.Response(200, json={**FILE, "frame": None})}
        )

        result = invoke(api, ["df", "design", DRAFT_ID, "--scenario", STORY_ID, "--design", LINK])

        assert result.exit_code == 1
        assert "whole Figma file" in text(result)
        assert "Your cart 1 (page Page 1)" in text(result)
        assert api.applied() == []

    def test_the_flag_refusing_the_apply_reads_as_not_enabled(self) -> None:
        api = Api()
        api.routes[f"POST {APPLY}"] = refusal(
            403, "forbidden", "Design criteria are not enabled for this workspace."
        )

        result = invoke(api, ["df", "design", DRAFT_ID, "--scenario", STORY_ID, "--design", LINK])

        assert result.exit_code == 1
        assert "Ask Minitap to enable design criteria" in text(result)


class TestDesignFrames:
    def test_lists_the_frames_and_names_the_linked_one(self) -> None:
        api = Api()

        result = invoke(api, ["--json", "design", "frames", LINK])

        assert result.exit_code == 0, text(result)
        body = json.loads(result.stdout)
        assert body["linked"]["name"] == "Your cart 1"
        assert [(f["name"], f["link"]) for f in body["frames"]] == [
            ("Bike lock 1", f"https://www.figma.com/design/{FILE_KEY}/?node-id=1-21"),
            ("Your cart 1", f"https://www.figma.com/design/{FILE_KEY}/?node-id=1-37"),
        ]

    def test_a_page_link_still_lists_the_frames(self) -> None:
        api = Api(
            routes={
                f"POST {FIGMA}/resolve": refusal(
                    422, "figma_not_a_frame", "This link points to a canvas, not a frame."
                )
            }
        )

        result = invoke(
            api, ["design", "frames", f"https://www.figma.com/design/{FILE_KEY}/QA?node-id=0-1"]
        )

        assert result.exit_code == 0, text(result)
        assert "Pick one of the frames below" in text(result)
        assert "Bike lock 1" in text(result)


class TestRunDesign:
    def test_shows_the_verdict_and_each_difference(self) -> None:
        design = {
            "comparisonId": "c1",
            "status": "evaluated",
            "verdict": "critical",
            "strictness": "layout_copy",
            "source": {"type": "figma", "frameName": "Your cart 1"},
            "failureReason": None,
            "differences": [
                {
                    "id": "d1",
                    "kind": "missing",
                    "title": "No checkout button",
                    "design": "A Checkout button",
                    "app": "Nothing",
                    "breaks": True,
                    "accepted": False,
                },
                {
                    "id": "d2",
                    "kind": "color",
                    "title": "Lighter total",
                    "design": "Black total",
                    "app": "Grey total",
                    "breaks": False,
                    "accepted": False,
                },
            ],
        }
        run = {
            "results": [
                {
                    "criterionId": "k1",
                    "content": "The screen looks like the design “Your cart 1”",
                    "platform": "ios",
                    "status": "failure",
                    "design": design,
                },
                {"criterionId": "k2", "content": "Text", "platform": "ios", "status": "success"},
            ]
        }
        api = Api(
            routes={f"GET /api/v1/apps/{APP_ID}/story-runs/{RUN_ID}": httpx.Response(200, json=run)}
        )

        shown = invoke(api, ["run", "design", RUN_ID])
        as_json = invoke(api, ["--json", "run", "design", RUN_ID])

        assert shown.exit_code == 0, text(shown)
        assert "“Your cart 1” (layout_copy): does not match" in text(shown)
        assert (
            "1. [missing, breaks] No checkout button — design: A Checkout button; app: Nothing"
            in text(shown)
        )
        (check,) = json.loads(as_json.stdout)
        assert [d["severity"] for d in check["design"]["differences"]] == ["breaks", "minor"]


def test_a_changeset_with_a_design_refused_by_the_flag_says_so(tmp_path: Path) -> None:
    changeset = tmp_path / "changeset.json"
    changeset.write_text(json.dumps({"ops": [{"op": "criterion.create", "storyRef": STORY_ID}]}))
    api = Api()
    api.routes[f"POST {APPLY}"] = refusal(
        403, "forbidden", "Design criteria are not enabled for this workspace."
    )

    result = invoke(api, ["df", "apply", DRAFT_ID, "--changeset", str(changeset)])

    assert result.exit_code == 1
    assert "Authentication failed" not in text(result)
    assert "Ask Minitap to enable design criteria" in text(result)

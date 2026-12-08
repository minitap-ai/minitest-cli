"""Turn a Figma link or an image into the design a criterion compares a screen with."""

import re
from pathlib import Path
from typing import Any

import httpx
import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.design_errors import (
    LISTS_FRAMES,
    NEEDS_SETTINGS,
    DesignProblem,
    design_problem,
    print_problem,
)
from minitest_cli.commands.run_helpers import handle_response_error
from minitest_cli.core.config import Settings
from minitest_cli.models.app import AppListResponse
from minitest_cli.utils.output import err_console

_FIGMA_FILE = re.compile(r"^https?://(?:[\w-]+\.)?figma\.com/(?:file|design|proto)/([A-Za-z0-9]+)")
_IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def figma_file_key(value: str) -> str | None:
    match = _FIGMA_FILE.match(value.strip())
    return match.group(1) if match else None


def frame_link(file_key: str, node_id: str) -> str:
    return f"https://www.figma.com/design/{file_key}/?node-id={node_id.replace(':', '-')}"


def _figma_path(app_id: str) -> str:
    return f"/api/v1/apps/{app_id}/design-sources/figma"


def _raise_for(resp: httpx.Response, file_key: str | None) -> None:
    problem = design_problem(resp, file_key=file_key)
    if problem is not None:
        raise problem
    handle_response_error(resp, resource="Design")


async def resolve_link(client: ApiClient, app_id: str, link: str) -> dict[str, Any]:
    """The file a link points to, its current version and the frame it names, if any."""
    file_key = figma_file_key(link)
    if file_key is None:
        raise DesignProblem("figma_invalid_request", f"'{link}' is not a Figma file link.")
    resp = await client.post(f"{_figma_path(app_id)}/resolve", json={"url": link})
    _raise_for(resp, file_key)
    return resp.json()


async def list_frames(client: ApiClient, app_id: str, file_key: str) -> dict[str, Any]:
    resp = await client.get(f"{_figma_path(app_id)}/files/{file_key}/frames")
    _raise_for(resp, file_key)
    return resp.json()


async def design_source(client: ApiClient, app_id: str, value: str, *, pin: bool) -> dict[str, Any]:
    """A Figma frame (at the file's current version when pinned) or an uploaded image."""
    if value.startswith(("http://", "https://")):
        body = await resolve_link(client, app_id, value)
        frame = body.get("frame")
        if frame is None:
            raise DesignProblem(
                "figma_whole_file",
                "This link points to the whole Figma file, not to one of its screens.",
                file_key=body["fileKey"],
            )
        return {
            "type": "figma",
            "fileKey": body["fileKey"],
            "nodeId": frame["nodeId"],
            "frameName": frame["name"],
            "page": frame["page"],
            "versionId": body["version"] if pin else None,
        }
    return await _uploaded(client, app_id, Path(value))


async def _uploaded(client: ApiClient, app_id: str, path: Path) -> dict[str, Any]:
    content_type = _IMAGE_TYPES.get(path.suffix.lower())
    if content_type is None or not path.is_file():
        raise DesignProblem(
            "design_not_an_image", f"'{path}' is neither a Figma link nor a PNG or JPEG file."
        )
    with path.open("rb") as image:
        resp = await client.upload_file(
            f"/api/v1/apps/{app_id}/test-files",
            files={"file": (path.name, image, content_type)},
            data={"purpose": "design_reference"},
        )
    _raise_for(resp, None)
    return {"type": "upload", "testFileId": resp.json()["id"]}


async def explain(
    problem: DesignProblem, client: ApiClient, settings: Settings, app_id: str
) -> typer.Exit:
    """Print the problem, its fix and, when it helps, the frames to pick from."""
    settings_url = ""
    if problem.code in NEEDS_SETTINGS:
        settings_url = await _integrations_settings_url(client, settings, app_id)
    print_problem(problem, settings_url)
    if problem.code in LISTS_FRAMES and problem.file_key:
        try:
            frames = (await list_frames(client, app_id, problem.file_key))["frames"]
        except (DesignProblem, httpx.HTTPError, typer.Exit):
            frames = []
        for frame in frames:
            err_console.print(
                f"  {frame['name']} (page {frame['page']}): "
                f"{frame_link(problem.file_key, frame['nodeId'])}",
                soft_wrap=True,
                markup=False,
                highlight=False,
            )
    return typer.Exit(code=problem.exit_code)


async def _integrations_settings_url(client: ApiClient, settings: Settings, app_id: str) -> str:
    base = settings.webapp_url.rstrip("/")
    try:
        resp = await client.get("/api/v1/apps")
        apps = AppListResponse.model_validate(resp.json()).apps if resp.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        apps = []
    tenant_id = next((app.tenant_id for app in apps if app.id == app_id), None)
    if tenant_id is None:
        return f"{base}/settings/integrations"
    return f"{base}/t/{tenant_id}/settings/integrations"

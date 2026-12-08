"""`minitest design`: the Figma frames a design criterion can compare a screen with."""

import re
from typing import Annotated, Any

import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.design_errors import DesignProblem
from minitest_cli.commands.design_sources import (
    explain,
    figma_file_key,
    frame_link,
    list_frames,
    resolve_link,
)
from minitest_cli.commands.run_helpers import resolve_app, run_api_call
from minitest_cli.utils.output import print_info, print_json, print_table, print_warning

app = typer.Typer(
    name="design",
    help="Figma designs that design criteria compare screens with (figma-design-criteria).",
)

_FILE_KEY = re.compile(r"^[A-Za-z0-9]+$")


@app.command(name="frames")
def frames(
    figma: Annotated[str, typer.Argument(help="Figma link (to the file or a frame) or file key.")],
) -> None:
    """List the frames of a Figma file, and say which one a frame link points to."""
    settings, app_id, json_mode = resolve_app()
    file_key = figma_file_key(figma) or (figma if _FILE_KEY.match(figma) else None)

    async def _run() -> dict[str, Any]:
        async with ApiClient(settings) as client:
            try:
                if file_key is None:
                    raise DesignProblem("figma_invalid_request", f"'{figma}' is not a Figma link.")
                linked = await _linked_frame(client, app_id, figma)
                listing = await list_frames(client, app_id, file_key)
            except DesignProblem as problem:
                raise await explain(problem, client, settings, app_id) from problem
        frames = [
            {**frame, "link": frame_link(file_key, frame["nodeId"])} for frame in listing["frames"]
        ]
        return {
            "fileKey": file_key,
            "fileName": listing["fileName"],
            "version": listing["version"],
            "linked": linked,
            "frames": frames,
        }

    result = run_api_call(_run())
    if json_mode:
        print_json(result)
        return
    if result["linked"] is not None:
        print_info(f"The link points to the frame “{result['linked']['name']}”.")
    print_table(
        ["Frame", "Page", "Node id", "Link"],
        [[f["name"], f["page"], f["nodeId"], f["link"]] for f in result["frames"]],
        title=f"{result['fileName']} — {len(result['frames'])} frame(s)",
    )


async def _linked_frame(client: ApiClient, app_id: str, figma: str) -> dict[str, Any] | None:
    """The frame a link names; a link to a page or a loose layer is reported, not fatal."""
    if "node-id=" not in figma:
        return None
    try:
        return (await resolve_link(client, app_id, figma))["frame"]
    except DesignProblem as problem:
        if problem.code != "figma_not_a_frame":
            raise
        print_warning(f"{problem.message} Pick one of the frames below.")
        return None

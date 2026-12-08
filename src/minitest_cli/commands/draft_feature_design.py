"""`minitest df design` — write a design criterion into a draft from a Figma link or an image."""

import uuid
from enum import StrEnum
from typing import Annotated, Any

import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.design_errors import DesignProblem, design_problem
from minitest_cli.commands.design_sources import design_source, explain
from minitest_cli.commands.draft_feature_helpers import base_path, handle_response_error
from minitest_cli.commands.run_helpers import ensure_uuid, resolve_app, run_api_call
from minitest_cli.utils.output import print_error, print_json, print_success

_SOURCE_HELP = "Figma link to a frame, or path of a PNG or JPEG screenshot of the design."


class DesignMatch(StrEnum):
    LAYOUT = "layout"
    LAYOUT_COPY = "layout_copy"
    LAYOUT_COPY_STYLE = "layout_copy_style"


def register(app: typer.Typer) -> None:
    @app.command(name="design")
    def write_design(
        draft_feature_id: Annotated[str, typer.Argument(help="Draft feature ID.")],
        design: Annotated[str, typer.Option("--design", help=_SOURCE_HELP)],
        scenario: Annotated[
            str | None,
            typer.Option(
                "--scenario",
                help="Scenario to add the design criterion to: its live id, or the id of a "
                "scenario this draft created.",
            ),
        ] = None,
        criterion: Annotated[
            str | None,
            typer.Option("--criterion", help="Design criterion whose design this replaces."),
        ] = None,
        match: Annotated[
            DesignMatch,
            typer.Option(
                "--match",
                help="layout: same elements in place; layout_copy: also the same texts; "
                "layout_copy_style: also colors and font sizes (Figma only).",
            ),
        ] = DesignMatch.LAYOUT_COPY,
        pin: Annotated[
            bool,
            typer.Option(
                "--pin/--follow",
                help="Compare with the Figma frame as it is now, or follow its latest version.",
            ),
        ] = False,
        ios: Annotated[str | None, typer.Option("--ios", help="iOS's own design.")] = None,
        android: Annotated[
            str | None, typer.Option("--android", help="Android's own design.")
        ] = None,
        web: Annotated[str | None, typer.Option("--web", help="The web's own design.")] = None,
    ) -> None:
        """Add a design criterion to a scenario of a draft, or replace a design criterion's design.

        The screen Mini captures during the run is compared with the design when the run ends.
        """
        settings, app_id, json_mode = resolve_app()
        ensure_uuid(draft_feature_id, kind="draft feature id")
        if (scenario is None) == (criterion is None):
            print_error("Pass either --scenario (to add a design criterion) or --criterion.")
            raise typer.Exit(code=1)
        if criterion is not None:
            ensure_uuid(criterion, kind="criterion id")
        platforms = {
            name: value
            for name, value in (("ios", ios), ("android", android), ("web", web))
            if value
        }

        async def _write() -> dict[str, Any]:
            async with ApiClient(settings) as client:
                try:
                    written = {
                        "strictness": match.value,
                        "source": await design_source(client, app_id, design, pin=pin),
                        "platformSources": {
                            name: await design_source(client, app_id, value, pin=pin)
                            for name, value in platforms.items()
                        },
                    }
                except DesignProblem as problem:
                    raise await explain(problem, client, settings, app_id) from problem
                op: dict[str, Any] = (
                    {"op": "criterion.create", "storyRef": scenario, "design": written}
                    if criterion is None
                    else {"op": "criterion.edit", "criterionId": criterion, "design": written}
                )
                resp = await client.post(
                    f"{base_path(app_id)}/{draft_feature_id}/apply",
                    json={"idempotencyKey": str(uuid.uuid4()), "ops": [op]},
                )
                problem = design_problem(resp)
                if problem is not None:
                    raise await explain(problem, client, settings, app_id)
                handle_response_error(resp)
                return {"applied": resp.json(), "design": written}

        result = run_api_call(_write())
        if json_mode:
            print_json(result)
            return
        source = result["design"]["source"]
        compared = (
            f"the Figma frame “{source['frameName']}”"
            if source["type"] == "figma"
            else "the uploaded design"
        )
        version = "pinned at its current version" if pin else "following its latest version"
        verb = "Added a design criterion" if criterion is None else "Replaced the design"
        detail = f", {version}" if source["type"] == "figma" else ""
        print_success(f"{verb}: the screen is compared with {compared} ({match.value}{detail}).")

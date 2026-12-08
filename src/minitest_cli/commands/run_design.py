"""`minitest run design` — how the screens of a scenario run compare with their designs."""

from typing import Annotated, Any

import typer
from rich.console import Console

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.run_helpers import (
    base_path,
    ensure_uuid,
    handle_response_error,
    resolve_app,
    run_api_call,
)
from minitest_cli.utils.output import print_info, print_json

_VERDICTS = {"passed": "matches", "warning": "differs a little", "critical": "does not match"}


def severity(difference: dict[str, Any]) -> str:
    """breaks: fails the criterion at its strictness; accepted: a reviewer said the app is right."""
    if difference.get("accepted"):
        return "accepted"
    return "breaks" if difference.get("breaks") else "minor"


def run_design(
    story_run_id: Annotated[str, typer.Argument(help="Scenario run ID.")],
    platform: Annotated[
        str | None, typer.Option("--platform", help="Only this platform (ios, android, web).")
    ] = None,
) -> None:
    """Show each design criterion of a scenario run: its verdict and how the screen differs."""
    settings, app_id, json_mode = resolve_app()
    ensure_uuid(story_run_id, kind="scenario run id")

    async def _fetch() -> dict[str, Any]:
        async with ApiClient(settings) as client:
            resp = await client.get(f"{base_path(app_id)}/{story_run_id}")
            handle_response_error(resp, resource="Scenario run")
            return resp.json()

    run = run_api_call(_fetch())
    checks = [
        {
            "criterionId": result.get("criterionId"),
            "content": result.get("content"),
            "platform": result.get("platform"),
            "status": result.get("status"),
            "design": {
                **result["design"],
                "differences": [
                    {**difference, "severity": severity(difference)}
                    for difference in result["design"].get("differences") or []
                ],
            },
        }
        for result in run.get("results") or []
        if result.get("design") and (platform is None or result.get("platform") == platform)
    ]
    if json_mode:
        print_json(checks)
        return
    if not checks:
        print_info("This run has no design criterion (or design criteria are off).")
        return
    for check in checks:
        _print_check(check)


def _print_check(check: dict[str, Any]) -> None:
    design = check["design"]
    source = design["source"]
    name = source.get("frameName") or "the uploaded design"
    if design["status"] == "captured":
        state = "captured, compared when the run ends"
    elif design["status"] == "failed":
        state = f"not compared: {design.get('failureReason') or 'unknown reason'}"
    else:
        state = _VERDICTS.get(design.get("verdict") or "", design.get("verdict") or "-")
    _line(f"{check['platform']} — “{name}” ({design['strictness']}): {state}")
    for number, difference in enumerate(design["differences"], start=1):
        _line(
            f"  {number}. [{difference['kind']}, {difference['severity']}] {difference['title']}"
            f" — design: {difference['design']}; app: {difference['app']}"
        )


def _line(text: str) -> None:
    Console().print(text, soft_wrap=True, markup=False, highlight=False)

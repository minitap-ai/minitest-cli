"""Declare the capabilities of Mini's that acceptance criteria use (media-audio, camera, ...)."""

from typing import Annotated, Any

import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.user_story_helpers import (
    base_path,
    get_app_flag,
    get_settings,
    handle_response_error,
    is_json_mode,
    run_api_call,
)
from minitest_cli.core.app_context import resolve_app_id
from minitest_cli.core.auth import require_auth
from minitest_cli.core.config import Settings
from minitest_cli.utils.output import output, print_error, print_success

CapabilityOption = Annotated[
    list[str] | None,
    typer.Option(
        "--capability",
        help=(
            "Capabilities a criterion uses: <id-or-index>:<capability>[,<capability>...] "
            "(repeatable), e.g. 2:media-audio. Ids from `minitest capabilities`; replaces that "
            "criterion's list."
        ),
    ),
]


def parse_capability_flags(values: list[str] | None) -> dict[str, list[str]]:
    """``{criterion selector: capability ids}``, flags naming one criterion merged."""
    wanted: dict[str, list[str]] = {}
    for value in values or []:
        selector, _, ids = value.partition(":")
        capabilities = [c.strip() for c in ids.split(",") if c.strip()]
        if not selector or not capabilities:
            print_error(
                f"Invalid --capability '{value}'. Expected <id-or-index>:<capability>[,...]."
            )
            raise typer.Exit(code=1)
        wanted.setdefault(selector, [])
        wanted[selector] += [c for c in capabilities if c not in wanted[selector]]
    return wanted


def _criterion_id(story: dict[str, Any], selector: str) -> str:
    if not selector.isdigit():
        return selector
    criteria = story.get("acceptanceCriteria") or []
    index = int(selector)
    if index < 1 or index > len(criteria):
        print_error(f"Criterion index {index} out of range (1-{len(criteria)}).")
        raise typer.Exit(code=1)
    return str(criteria[index - 1]["criterionId"])


async def put_capabilities(
    client: ApiClient, app_id: str, story: dict[str, Any], wanted: dict[str, list[str]]
) -> list[str]:
    """Set each named criterion's capabilities; an index is 1-based in ``story``'s criteria."""
    ids = []
    for selector, capabilities in wanted.items():
        criterion_id = _criterion_id(story, selector)
        resp = await client.put(
            f"/api/v1/apps/{app_id}/criteria/{criterion_id}/capabilities",
            json={"capabilities": capabilities},
        )
        handle_response_error(resp)
        ids.append(criterion_id)
    return ids


async def apply_capabilities(
    client: ApiClient, app_id: str, story: dict[str, Any], wanted: dict[str, list[str]]
) -> dict[str, Any]:
    """Set them, then return the scenario as the server now reads it."""
    if not wanted:
        return story
    await put_capabilities(client, app_id, story, wanted)
    resp = await client.get(f"{base_path(app_id)}/{story['id']}")
    handle_response_error(resp)
    return resp.json()


def set_story_capabilities(
    settings: Settings, app_id: str, story: dict[str, Any], wanted: dict[str, list[str]]
) -> dict[str, Any]:
    """``apply_capabilities`` from a command that already holds the scenario."""
    if not wanted:
        return story

    async def _run() -> dict[str, Any]:
        async with ApiClient(settings) as client:
            return await apply_capabilities(client, app_id, story, wanted)

    return run_api_call(_run())


def set_capabilities(
    user_story_id: Annotated[str, typer.Argument(help="Scenario ID.")],
    criterion: Annotated[
        str,
        typer.Argument(
            help=(
                "Criterion: 1-based index on a live scenario, or criterion ID (needed for a "
                "criterion created in a draft)."
            )
        ),
    ],
    capabilities: Annotated[
        list[str] | None,
        typer.Argument(help="Capability ids, e.g. media-audio camera. None with --clear."),
    ] = None,
    clear: Annotated[bool, typer.Option("--clear", help="Remove every capability.")] = False,
) -> None:
    """Set the capabilities of Mini's a criterion uses (replaces its list).

    A device that cannot cover them (a cloud device cannot hear sound, a phone model whose
    qualification found them failing) skips the scenario instead of failing it.
    """
    if bool(capabilities) == clear:
        print_error("Pass capability ids, or --clear.")
        raise typer.Exit(code=1)
    settings = get_settings()
    json_mode = is_json_mode()
    require_auth(settings)
    app_id = resolve_app_id(settings, get_app_flag())
    wanted = list(dict.fromkeys(capabilities or []))

    async def _run() -> str:
        async with ApiClient(settings) as client:
            story: dict[str, Any] = {}
            if criterion.isdigit():
                resp = await client.get(f"{base_path(app_id)}/{user_story_id}")
                handle_response_error(resp)
                story = resp.json()
            [criterion_id] = await put_capabilities(client, app_id, story, {criterion: wanted})
            return criterion_id

    criterion_id = run_api_call(_run())
    if json_mode:
        output({"criterionId": criterion_id, "capabilities": wanted}, json_mode=True)
        return
    if wanted:
        print_success(f"Criterion {criterion_id} uses: {', '.join(wanted)}.")
    else:
        print_success(f"Criterion {criterion_id} uses no capability.")

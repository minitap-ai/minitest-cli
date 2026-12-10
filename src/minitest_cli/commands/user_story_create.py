"""User-story create command."""

from pathlib import Path
from typing import Annotated, Any

import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.execution_constraints import (
    PhysicalOnlyOption,
    ModelOption,
    constraint_fields,
    report_constraints,
)
from minitest_cli.commands.persona_helpers import resolve_persona_id
from minitest_cli.commands.user_story_capabilities import (
    CapabilityOption,
    apply_capabilities,
    parse_capability_flags,
)
from minitest_cli.commands.user_story_camera import (
    CameraMediaOption,
    resolve_camera_media_file_id,
    resolve_camera_source,
)
from minitest_cli.commands.tags_helpers import LegacyTypeOption, TagOption, collect_tag_names
from minitest_cli.commands.user_story_device_count import DeviceCountCreateOption
from minitest_cli.commands.user_story_iap import InAppPurchasesOption, report_in_app_purchases
from minitest_cli.commands.user_story_helpers import (
    base_path,
    get_app_flag,
    get_settings,
    handle_response_error,
    is_json_mode,
    run_api_call,
)
from minitest_cli.commands.user_story_personas import format_bound_personas
from minitest_cli.core.app_context import resolve_app_id
from minitest_cli.core.auth import require_auth
from minitest_cli.utils.output import output, print_error, print_info, print_success


def create_user_story(
    name: Annotated[str, typer.Option("--name", help="Scenario name.")],
    tag: TagOption = None,
    user_story_type: LegacyTypeOption = None,
    description: Annotated[
        str | None, typer.Option("--description", help="Scenario description.")
    ] = None,
    criteria: Annotated[
        list[str] | None, typer.Option("--criteria", help="Acceptance criteria (repeatable).")
    ] = None,
    capability: CapabilityOption = None,
    depends_on: Annotated[
        list[str] | None,
        typer.Option(
            "--depends-on",
            help=(
                "Parent scenario IDs this scenario depends on (repeatable). "
                "Validated server-side after creation: same-app, no cycles, "
                "references must exist."
            ),
        ),
    ] = None,
    persona: Annotated[
        list[str] | None,
        typer.Option(
            "--persona",
            help="Persona ID or name Mini plays (repeatable); it signs in with one of its "
            "test accounts.",
        ),
    ] = None,
    device_count: DeviceCountCreateOption = None,
    camera_media: CameraMediaOption = None,
    in_app_purchases: InAppPurchasesOption = None,
    physical_only: PhysicalOnlyOption = None,
    models: ModelOption = None,
    idempotency_key: Annotated[
        str | None,
        typer.Option(
            "--idempotency-key",
            help="Opaque 1-255 character key for idempotent creation retries.",
        ),
    ] = None,
) -> None:
    """Create a new scenario."""
    if idempotency_key is not None and not 1 <= len(idempotency_key) <= 255:
        raise typer.BadParameter(
            "must contain between 1 and 255 characters",
            param_hint="--idempotency-key",
        )
    settings = get_settings()
    json_mode = is_json_mode()
    require_auth(settings)
    app_id = resolve_app_id(settings, get_app_flag())
    camera_source = resolve_camera_source(camera_media)
    capabilities = parse_capability_flags(capability)
    constraints = constraint_fields(physical_only, models)
    payload: dict[str, Any] = {"name": name, **constraints}
    tags = collect_tag_names(tag, user_story_type)
    if tags:
        payload["tags"] = tags
    if description is not None:
        payload["description"] = description
    if criteria:
        payload["acceptance_criteria"] = list(criteria)
    if device_count is not None:
        payload["deviceCount"] = device_count
    if isinstance(camera_source, str):
        payload["camera_media_file_id"] = camera_source
    if in_app_purchases is not None:
        payload["requiresInAppPurchases"] = in_app_purchases

    async def _run() -> dict[str, Any]:
        async with ApiClient(settings) as client:
            if isinstance(camera_source, Path):
                payload["camera_media_file_id"] = await resolve_camera_media_file_id(
                    client, app_id, camera_source
                )
            if persona:
                payload["personaIds"] = [
                    await resolve_persona_id(client, app_id, ref) for ref in persona
                ]
            request_options: dict[str, Any] = {"json": payload}
            if idempotency_key is not None:
                request_options["headers"] = {"Idempotency-Key": idempotency_key}
            resp = await client.post(base_path(app_id), **request_options)
            handle_response_error(resp)
            created = resp.json()
            if depends_on:
                story_id = created.get("id")
                if not story_id:
                    print_error("Server did not return an id for the new scenario.")
                    raise typer.Exit(code=1)
                patch_resp = await client.patch(
                    f"{base_path(app_id)}/{story_id}",
                    json={"dependsOn": list(depends_on)},
                )
                handle_response_error(patch_resp)
                created = patch_resp.json()
            return await apply_capabilities(client, app_id, created, capabilities)

    data = run_api_call(_run())
    if not json_mode:
        print_success(f"Scenario created: {data.get('id', '')}")
        bound = format_bound_personas(data)
        if bound:
            print_info(f"Personas: {bound}")
        report_in_app_purchases(data, in_app_purchases)
        if constraints:
            report_constraints(data, always=True)
    output(data, json_mode=json_mode)

"""User-story modification commands: update, delete."""

from typing import Annotated

import typer

from minitest_cli.commands.user_story_camera import (
    CameraMediaOption,
    ClearCameraMediaOption,
    resolve_camera_source,
)
from minitest_cli.commands.user_story_device_count import (
    DeviceCountUpdateOption,
    parse_device_count,
)
from minitest_cli.commands import execution_constraints, tags_helpers, user_story_capabilities
from minitest_cli.commands.user_story_iap import InAppPurchasesOption
from minitest_cli.commands.user_story_helpers import (
    get_app_flag,
    get_settings,
    is_json_mode,
    run_api_call,
)
from minitest_cli.commands.user_story_criterion_edits import (
    RevertCriterionOption,
    SetCriterionOption,
    parse_criterion_edit_flags,
)
from minitest_cli.commands.user_story_personas import ClearPersonasOption, PersonaUpdateOption
from minitest_cli.commands.user_story_overrides import (
    guard_conflicting_flags,
    parse_clear_override,
    parse_set_override,
)
from minitest_cli.commands.user_story_update import (
    build_update_payload,
    patch_user_story,
    print_update_summary,
)
from minitest_cli.core.app_context import resolve_app_id
from minitest_cli.core.auth import require_auth
from minitest_cli.utils.output import output, print_warning


def update_user_story(
    user_story_id: Annotated[str, typer.Argument(help="Scenario ID.")],
    name: Annotated[str | None, typer.Option("--name", help="New scenario name.")] = None,
    tag: tags_helpers.TagOption = None,
    clear_tags: tags_helpers.ClearTagsOption = False,
    user_story_type: tags_helpers.LegacyTypeOption = None,
    description: Annotated[
        str | None, typer.Option("--description", help="New description.")
    ] = None,
    criteria: Annotated[
        list[str] | None,
        typer.Option("--criteria", help="Replace acceptance criteria (repeatable)."),
    ] = None,
    add_criteria: Annotated[
        list[str] | None,
        typer.Option("--add-criteria", help="Append acceptance criteria (repeatable)."),
    ] = None,
    set_criterion: SetCriterionOption = None,
    revert_criterion: RevertCriterionOption = None,
    capability: user_story_capabilities.CapabilityOption = None,
    override: Annotated[
        list[str] | None,
        typer.Option(
            "--override",
            help="Set a criterion's override: <platform>:<id-or-index>:<text> (repeatable).",
        ),
    ] = None,
    clear_override: Annotated[
        list[str] | None,
        typer.Option(
            "--clear-override",
            help="Clear a criterion's override: <platform>:<id-or-index> (repeatable).",
        ),
    ] = None,
    depends_on: Annotated[
        list[str] | None,
        typer.Option(
            "--depends-on",
            help=(
                "Replace the full set of parent scenario IDs (repeatable). Validated "
                "server-side: same-app, no cycles, no self-loops, references must exist."
            ),
        ),
    ] = None,
    remove_dependency: Annotated[
        list[str] | None,
        typer.Option(
            "--remove-dependency",
            help=(
                "Remove specific parent scenario IDs from the existing set (repeatable). "
                "Ignored when --depends-on is also provided."
            ),
        ),
    ] = None,
    persona: PersonaUpdateOption = None,
    clear_personas: ClearPersonasOption = False,
    device_count: DeviceCountUpdateOption = None,
    camera_media: CameraMediaOption = None,
    clear_camera_media: ClearCameraMediaOption = False,
    in_app_purchases: InAppPurchasesOption = None,
    physical_only: execution_constraints.PhysicalOnlyOption = None,
    models: execution_constraints.ModelOption = None,
    clear_models: execution_constraints.ClearModelsOption = False,
) -> None:
    """Update an existing scenario (partial update)."""
    settings = get_settings()
    json_mode = is_json_mode()
    require_auth(settings)
    app_id = resolve_app_id(settings, get_app_flag())

    capabilities = user_story_capabilities.parse_capability_flags(capability)
    set_overrides = [parse_set_override(v) for v in (override or [])]
    clear_overrides = [parse_clear_override(v) for v in (clear_override or [])]
    set_criteria, revert_criteria = parse_criterion_edit_flags(
        set_criterion, revert_criterion, criteria=criteria, add_criteria=add_criteria
    )
    guard_conflicting_flags(
        criteria=criteria,
        add_criteria=add_criteria,
        persona=persona,
        clear_personas=clear_personas,
        camera_media=camera_media,
        clear_camera_media=clear_camera_media,
        has_overrides=bool(set_overrides or clear_overrides),
    )

    camera_source = resolve_camera_source(camera_media)
    constraints = execution_constraints.constraint_fields(
        physical_only, models, clear_models=clear_models
    )

    tags = tags_helpers.update_tag_names(tag, user_story_type, clear_tags=clear_tags)

    device_count_provided = device_count is not None
    device_count_value = parse_device_count(device_count) if device_count_provided else None

    if depends_on is not None and remove_dependency:
        print_warning("--remove-dependency ignored when --depends-on is set.")

    # Criteria/override/dependency edits defer the payload until the live story is read.
    needs_current_story_deps = depends_on is None and bool(remove_dependency)
    criterion_edits = set_overrides or clear_overrides or set_criteria or revert_criteria
    needs_current_story = bool(
        criteria is not None or add_criteria or needs_current_story_deps or criterion_edits
    )

    payload = build_update_payload(
        name=name,
        tags=tags,
        description=description,
        depends_on=depends_on,
        persona=persona,
        clear_personas=clear_personas,
        device_count_provided=device_count_provided,
        device_count_value=device_count_value,
        camera_source=camera_source,
        clear_camera_media=clear_camera_media,
        in_app_purchases=in_app_purchases,
        execution_constraints=constraints,
        needs_current_story=needs_current_story,
        has_capability_edits=bool(capabilities),
    )

    data = run_api_call(
        patch_user_story(
            settings,
            app_id,
            user_story_id,
            payload,
            camera_source=camera_source,
            needs_current_story=needs_current_story,
            criteria=criteria,
            add_criteria=add_criteria,
            remove_dependency=remove_dependency,
            subtract_deps=needs_current_story_deps,
            set_overrides=set_overrides,
            clear_overrides=clear_overrides,
            set_criteria=set_criteria,
            revert_criteria=revert_criteria,
        )
    )
    data = user_story_capabilities.set_story_capabilities(settings, app_id, data, capabilities)
    if not json_mode:
        print_update_summary(
            data,
            user_story_id=user_story_id,
            clear_personas=clear_personas,
            persona=persona,
            device_count_provided=device_count_provided,
            device_count_value=device_count_value,
            clear_camera_media=clear_camera_media,
            in_app_purchases=in_app_purchases,
            constraints_changed=bool(constraints),
        )
    output(data, json_mode=json_mode)

"""Where a scenario may run (physical phones only, given phone models), on scenarios and tags."""

from typing import Annotated, Any

import typer

from minitest_cli.utils.output import print_error, print_info, print_warning

FIELDS = ("allowedBackends", "allowedModels")
UNAVAILABLE = {
    "conflict": "its settings share no target",
    "no_physical_phone": "the workspace has no physical phone",
    "no_allowed_model": "the workspace has no phone of an allowed model",
    "no_purchase_phone": "no allowed phone can make in-app purchases",
}

PhysicalOnlyOption = Annotated[
    bool | None,
    typer.Option(
        "--physical-only/--any-device",
        help=(
            "Run only on physical (farm) phones, never on cloud simulators or emulators; "
            "--any-device lifts it. Omit to leave unchanged (off on create)."
        ),
    ),
]
ModelOption = Annotated[
    list[str] | None,
    typer.Option(
        "--model",
        help=(
            "Run only on phones of this model, named as `minitest targets models` lists it "
            "(e.g. 'iPhone 13'). Repeatable; replaces the set and implies --physical-only."
        ),
    ),
]
ClearModelsOption = Annotated[
    bool, typer.Option("--clear-models", help="Allow every phone model. Excludes --model.")
]


def constraint_fields(
    physical_only: bool | None, models: list[str] | None, *, clear_models: bool = False
) -> dict[str, Any]:
    """The ``allowedBackends`` / ``allowedModels`` edits; an explicit None clears one."""
    if models and clear_models:
        print_error("Use either --model or --clear-models, not both.")
        raise typer.Exit(code=1)
    if models and physical_only is False:
        print_error("--model keeps runs on physical phones; drop --any-device.")
        raise typer.Exit(code=1)
    fields: dict[str, Any] = {}
    if physical_only is not None:
        fields["allowedBackends"] = ["physical"] if physical_only else None
    if clear_models:
        fields["allowedModels"] = None
    elif models:
        fields["allowedModels"] = list(dict.fromkeys(m.strip() for m in models))
    return fields


def effective_constraints(item: dict[str, Any]) -> dict[str, Any] | None:
    """A scenario's limits with its tags' when the server resolved them, else the item's own."""
    if "effectiveExecutionConstraints" in item:
        return item["effectiveExecutionConstraints"]
    if all(item.get(field) is None for field in FIELDS):
        return None
    return {field: item.get(field) for field in FIELDS}


def describe_constraints(constraints: dict[str, Any]) -> str:
    models = constraints.get("allowedModels")
    if models is not None:
        return ", ".join(models) if models else "no phone model"
    backends = constraints.get("allowedBackends")
    if backends is not None:
        return f"{', '.join(backends)} only" if backends else "no backend"
    return "any device"


def constraints_cell(item: dict[str, Any]) -> str:
    """Compact list-table marker of a scenario's or tag's limits."""
    constraints = effective_constraints(item)
    if not constraints:
        return ""
    models = constraints.get("allowedModels")
    if models is not None:
        return ", ".join(models) or "none"
    return ",".join(constraints.get("allowedBackends") or []) or "none"


def report_constraints(item: dict[str, Any], *, always: bool) -> None:
    """Print where it may run and which setting limits it; ``always`` also prints 'any'."""
    constraints = effective_constraints(item)
    if not constraints:
        if always:
            print_info("Runs on: any device")
        return
    print_info(f"Runs on: {describe_constraints(constraints)}")
    for source in constraints.get("sources") or []:
        origin = f"tag {source.get('tagName')}" if source.get("tagId") else "scenario"
        print_info(f"  from {origin}: {describe_constraints(source)}")
    reason = constraints.get("unavailable")
    if reason:
        print_warning(f"No target of this workspace can run it: {UNAVAILABLE.get(reason, reason)}.")

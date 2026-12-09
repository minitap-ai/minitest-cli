from typing import Annotated, Any

import typer

PersonaUpdateOption = Annotated[
    list[str] | None,
    typer.Option(
        "--persona",
        help="Replace the personas Mini plays with these IDs or names (repeatable). "
        "Omit to leave as-is.",
    ),
]
ClearPersonasOption = Annotated[
    bool,
    typer.Option(
        "--clear-personas",
        help="Play no persona: the scenario runs as New user. Excludes --persona.",
    ),
]


def format_bound_personas(story_data: dict[str, Any]) -> str:
    """The personas a scenario plays, by name, for table cells and summaries."""
    personas = story_data.get("personas") or []
    return ", ".join(str(p.get("name") or p.get("id")) for p in personas if isinstance(p, dict))

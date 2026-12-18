"""Minitest CLI – Typer application entry point."""

from typing import Annotated

import typer

from minitest_cli import __version__
from minitest_cli.commands import (
    app_knowledge,
    app_skill,
    apps,
    auth,
    batch,
    build,
    capabilities,
    design,
    draft,
    draft_feature,
    env,
    flow_types,
    glossary,
    init,
    issues,
    knowledge,
    knowledge_documents,
    members,
    persona,
    pr,
    reference,
    run,
    schedules,
    script_runs,
    screens,
    secret,
    skill,
    tags,
    targets_catalog,
    test_account,
    test_file,
    upgrade,
    user_story,
    user_story_bindings,
    workspace_private_network,
)
from minitest_cli.core.config import get_settings
from minitest_cli.utils.update_check import check_for_updates

app = typer.Typer(
    name="minitest",
    help="Minitest CLI – command-line interface for the Minitest testing platform.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)

app.add_typer(init.app)
app.add_typer(auth.app)
app.add_typer(apps.app)
app.add_typer(capabilities.app)
app.add_typer(user_story.app)
app.add_typer(user_story_bindings.app)
app.add_typer(user_story.legacy_app)
app.add_typer(user_story_bindings.legacy_app)
app.add_typer(draft.app)
app.add_typer(draft_feature.app)
app.add_typer(design.app)
app.add_typer(pr.app)
app.add_typer(persona.app)
app.add_typer(test_account.app)
app.add_typer(test_file.app)
app.add_typer(tags.app)
app.add_typer(flow_types.app)
app.add_typer(app_knowledge.app)
app.add_typer(knowledge_documents.brief_app)
app.add_typer(knowledge_documents.app_guide_app)
app.add_typer(glossary.app)
app.add_typer(knowledge.app)
app.add_typer(app_skill.app)
app.add_typer(secret.app)
app.add_typer(screens.app)
app.add_typer(build.app)
app.add_typer(env.app)
app.add_typer(workspace_private_network.app)
app.add_typer(run.app)
app.add_typer(schedules.app)
app.add_typer(members.app)
app.add_typer(targets_catalog.app)
app.add_typer(issues.app)
app.add_typer(batch.app)
app.add_typer(script_runs.app)
app.add_typer(skill.app)
app.command(name="reference", help=reference.HELP)(reference.reference)
app.add_typer(upgrade.app)


def _version_callback(value: bool) -> None:
    if value:
        print(f"minitest-cli {__version__}")  # noqa: T201
        raise typer.Exit()


@app.callback()
def main(
    context: typer.Context,
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-v",
            help="Show CLI version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
    json: Annotated[  # noqa: A002
        bool,
        typer.Option(
            "--json",
            help="Output JSON to stdout. Diagnostics go to stderr.",
        ),
    ] = False,
    app_id: Annotated[
        str | None,
        typer.Option(
            "--app",
            help="Target app ID or name. Overrides MINITEST_APP_ID.",
        ),
    ] = None,
) -> None:
    """Global options applied before any subcommand."""
    settings = get_settings()

    # Store global state in the Typer context
    ctx = typer.Context
    ctx.json_mode = json  # type: ignore[attr-defined]
    ctx.app_flag = app_id  # type: ignore[attr-defined]
    ctx.settings = settings  # type: ignore[attr-defined]

    # Non-blocking update check; `minitest upgrade` does the update itself.
    check_for_updates(settings, allow_auto_update=context.invoked_subcommand != "upgrade")

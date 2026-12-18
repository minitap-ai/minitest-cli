"""Report flags shared by `minitest schedules create|update`: where the report goes, its prompt."""

from pathlib import Path
from typing import Annotated

import typer

from minitest_cli.commands.schedules_options import Report
from minitest_cli.models.tenant_roles import TenantRole

NoSlackOpt = Annotated[
    bool,
    typer.Option(
        "--no-slack", help="Post nothing to Slack (clears the channel).", rich_help_panel=Report
    ),
]
EmailMemberOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--email-member",
        help="Email the report to this workspace member, by email or user ID (repeatable)."
        " See `minitest members list`.",
        rich_help_panel=Report,
    ),
]
EmailRoleOpt = Annotated[
    list[TenantRole] | None,
    typer.Option(
        "--email-role",
        help="Email the report to every member with this role (repeatable).",
        rich_help_panel=Report,
    ),
]
ReportPromptOpt = Annotated[
    str | None,
    typer.Option(
        "--report-prompt",
        help="What the agent writing the report should focus on. Empty: the default prompt.",
        rich_help_panel=Report,
    ),
]
ReportPromptFileOpt = Annotated[
    Path | None,
    typer.Option(
        "--report-prompt-file",
        help="Read the report prompt from this file.",
        exists=True,
        dir_okay=False,
        rich_help_panel=Report,
    ),
]
ClearEmailOpt = Annotated[
    bool,
    typer.Option("--clear-email", help="Remove every email recipient.", rich_help_panel=Report),
]
DropEmailMemberOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--drop-email-member",
        help="Stop emailing this member, by email or user ID (repeatable).",
        rich_help_panel=Report,
    ),
]
DropEmailRoleOpt = Annotated[
    list[TenantRole] | None,
    typer.Option(
        "--drop-email-role", help="Stop emailing this role (repeatable).", rich_help_panel=Report
    ),
]

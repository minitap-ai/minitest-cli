"""The Report flags of `minitest schedules create|update`: Slack off, email recipients, prompt."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from minitest_cli.commands.members import fetch_members, find_member, member_emails
from minitest_cli.commands.schedules_spec import fail
from minitest_cli.commands.user_story_helpers import get_settings
from minitest_cli.models.tenant_roles import TenantRole


@dataclass
class ReportFlags:
    no_slack: bool = False
    email_members: list[str] | None = None
    email_roles: list[TenantRole] | None = None
    prompt: str | None = None
    prompt_file: Path | None = None
    clear_email: bool = False
    drop_members: list[str] | None = None
    drop_roles: list[TenantRole] | None = None

    @property
    def email_given(self) -> bool:
        return bool(
            self.email_members
            or self.email_roles
            or self.clear_email
            or self.drop_members
            or self.drop_roles
        )

    def prompt_fields(self) -> dict[str, Any]:
        if self.prompt is not None and self.prompt_file is not None:
            fail("Pass --report-prompt or --report-prompt-file, not both.")
        text = self.prompt_file.read_text(encoding="utf-8") if self.prompt_file else self.prompt
        if text is None:
            return {}
        return {"reportPrompt": text.strip() or None}


def _user_ids(refs: list[str], members: list[dict[str, Any]], *, strict: bool) -> list[str]:
    ids = []
    for ref in refs:
        member = find_member(members, ref)
        if member is not None:
            ids.append(str(member["userId"]))
        elif strict or "@" in ref:
            fail(f"{ref} is not a member of this workspace. See `minitest members list`.")
        else:
            ids.append(ref.strip())
    return ids


def _merge(current: list[str], drop: list[str], add: list[str]) -> list[str]:
    kept = [value for value in current if value not in drop]
    return list(dict.fromkeys([*kept, *add]))


async def email_recipients(
    flags: ReportFlags, current: dict[str, Any] | None, app_id: str
) -> dict[str, Any] | None:
    """The recipients to store, or None when no email flag was passed."""
    if not flags.email_given:
        return None
    members = []
    if flags.email_members or flags.drop_members:
        members = await fetch_members(get_settings(), app_id)
    added = _user_ids(flags.email_members or [], members, strict=True)
    dropped = _user_ids(flags.drop_members or [], members, strict=False)
    base = {} if flags.clear_email else current or {}
    return {
        "userIds": _merge(base.get("userIds") or [], dropped, added),
        "roles": _merge(
            base.get("roles") or [],
            [role.value for role in flags.drop_roles or []],
            [role.value for role in flags.email_roles or []],
        ),
    }


async def recipient_emails(schedule: dict[str, Any]) -> dict[str, str]:
    """Labels for the schedule's email members, fetched only when it has some."""
    if not (schedule.get("emailRecipients") or {}).get("userIds") or not schedule.get("appId"):
        return {}
    return await member_emails(get_settings(), str(schedule["appId"]))

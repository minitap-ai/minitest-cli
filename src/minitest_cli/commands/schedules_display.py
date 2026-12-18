"""Plain-words rendering of schedules: cadence, scope, platforms, ETA."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from minitest_cli.commands.schedules_spec import DAY_NAMES, DAY_PRESETS
from minitest_cli.models.target_labels import CLOUD_DEVICES, OS_NAMES
from minitest_cli.models.targets import target_label

_DAY_PRESET_LABELS = {"weekdays": "Weekdays", "weekends": "Weekends", "every-day": "Every day"}


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def days_label(days: list[int]) -> str:
    for preset, label in _DAY_PRESET_LABELS.items():
        if sorted(days) == DAY_PRESETS[preset]:
            return label
    return ", ".join(DAY_NAMES[d].title() for d in sorted(days))


def cadence_label(schedule: dict[str, Any]) -> str:
    time_of_day = str(schedule.get("timeOfDay", ""))[:5]
    return f"{days_label(schedule.get('days') or [])} at {time_of_day} {schedule.get('timezone')}"


def local_time(value: str | None, timezone: str | None) -> str:
    if not value:
        return "-"
    moment = datetime.fromisoformat(value)
    if timezone:
        moment = moment.astimezone(ZoneInfo(timezone))
    return moment.strftime("%a %d %b %H:%M")


def duration_label(seconds: int | None) -> str:
    if seconds is None:
        return "-"
    minutes = round(seconds / 60)
    return f"~{minutes} min" if minutes else "<1 min"


def scope_label(scope: dict[str, Any], scenario_count: int | None = None) -> str:
    mode = scope.get("mode")
    if mode == "tags":
        label = plural(len(scope.get("tagIds") or []), "tag")
        excluded = len(scope.get("excludedIds") or [])
        label += f" minus {plural(excluded, 'scenario')}" if excluded else ""
    elif mode == "pick":
        label = "Picked scenarios"
    else:
        label = "Whole suite"
    return label if scenario_count is None else f"{label} · {plural(scenario_count, 'scenario')}"


def _source_label(source: dict[str, Any] | None) -> str:
    if not source or source.get("mode") == "latest":
        return "latest build"
    if source.get("mode") == "fixed":
        return f"build {source.get('buildId')}"
    if source.get("mode") == "branch":
        return f"branch {source.get('branch')}"
    return str(source.get("url"))


def _native_label(target: dict[str, Any]) -> str:
    platform, os = str(target.get("platform", "")), target.get("osVersion")
    if target.get("backend") == "physical":
        name = (
            str(target.get("deviceModel") or "") or f"{OS_NAMES.get(platform, platform)} physical"
        )
    elif os:
        name = CLOUD_DEVICES.get((platform, target.get("deviceType") or "phone"), platform)
    else:
        return target_label(platform, None, None, target.get("deviceType"))
    return f"{name} · {OS_NAMES.get(platform, platform)} {os}" if os else name


def where_label(schedule: dict[str, Any]) -> str:
    parts = []
    builds = schedule.get("buildSources") or {}
    for target in schedule.get("targets") or []:
        platform, browser = target.get("platform"), target.get("browser")
        if browser:
            label = f"{browser.title()} · {'Android' if platform == 'android' else 'iOS'}"
            if platform == "web":
                label = target_label(platform, browser, target.get("viewport") or "pc")
            parts.append(label)
            continue
        parts.append(f"{_native_label(target)} ({_source_label(builds.get(platform))})")
    web_source = schedule.get("webSource")
    where = ", ".join(parts)
    return f"{where} on {_source_label(web_source)}" if web_source else where


_ROLE_LABELS = {"owner": "owners", "admin": "admins", "user": "members", "viewer": "viewers"}


def outputs_label(schedule: dict[str, Any], emails: dict[str, str] | None = None) -> str:
    channel_id = schedule.get("slackChannelId")
    slack = (
        f"Slack #{schedule.get('slackChannelName') or channel_id} ({channel_id})"
        if channel_id
        else "no Slack"
    )
    recipients = schedule.get("emailRecipients") or {}
    names = [str(_ROLE_LABELS.get(role, role)) for role in recipients.get("roles") or []]
    names += [str((emails or {}).get(uid, uid)) for uid in recipients.get("userIds") or []]
    email = f"email to {', '.join(names)}" if names else "no email"
    all_clear = "" if schedule.get("postAllClear", True) else " (problems only)"
    return f"{slack}, {email}{all_clear}"


def prompt_label(schedule: dict[str, Any]) -> str:
    prompt = (schedule.get("reportPrompt") or "").strip()
    if not prompt:
        return "default"
    first, _, rest = prompt.partition("\n")
    return f"{first}…" if rest.strip() else first


def schedule_rows(schedule: dict[str, Any], emails: dict[str, str] | None = None) -> dict[str, str]:
    paused = schedule.get("paused")
    return {
        "Name": str(schedule.get("name")),
        "ID": str(schedule.get("id", "-")),
        "Status": "Paused" if paused else "On",
        "When": cadence_label(schedule),
        "Next run": "-" if paused else local_time(schedule.get("nextRunAt"), schedule["timezone"]),
        "What runs": scope_label(schedule.get("scope") or {}, schedule.get("scenarioCount")),
        "Where": where_label(schedule),
        "Duration": duration_label(schedule.get("etaSeconds")),
        "Report": outputs_label(schedule, emails),
        "Prompt": prompt_label(schedule),
    }


def print_schedule(schedule: dict[str, Any], emails: dict[str, str] | None = None) -> None:
    for key, value in schedule_rows(schedule, emails).items():
        print(f"{key + ':':<11} {value}")  # noqa: T201

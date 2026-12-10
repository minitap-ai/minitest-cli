"""Shared helpers for user-story commands: API paths, response handling, formatting."""

import asyncio
from collections.abc import Coroutine
from typing import Any

import httpx
import typer

from minitest_cli.commands.validation_errors import validation_errors

from minitest_cli.api.errors import format_network_error
from minitest_cli.commands.user_story_device_count import effective_device_count
from minitest_cli.commands.execution_constraints import constraints_cell
from minitest_cli.commands.user_story_iap import requires_in_app_purchases
from minitest_cli.commands.user_story_personas import format_bound_personas
from minitest_cli.api.client import ApiClient
from minitest_cli.core.config import Settings
from minitest_cli.models.user_story import (
    CriterionVersionResponse,
    UserStoryDetailResponse,
    UserStoryListResponse,
)
from minitest_cli.utils.output import print_error

EXIT_NETWORK_ERROR = 3
EXIT_NOT_FOUND = 4

USER_STORY_TABLE_HEADERS = ["ID", "Name", "Tags", "Description", "Acceptance Criteria", "Personas"]


def get_settings() -> Settings:
    return typer.Context.settings  # type: ignore[attr-defined]


def is_json_mode() -> bool:
    return typer.Context.json_mode  # type: ignore[attr-defined]


def get_app_flag() -> str | None:
    return typer.Context.app_flag  # type: ignore[attr-defined]


def base_path(app_id: str) -> str:
    return f"/api/v1/apps/{app_id}/user-stories"


def extract_detail(resp: httpx.Response) -> str | None:
    """Human-readable error from a FastAPI ``detail`` (string or structured) or ``message`` body."""
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(body, dict):
        return None
    detail = body.get("detail")
    if isinstance(detail, dict):
        message = detail.get("message") or detail.get("kind") or ""
        ids = detail.get("ids")
        if ids:
            return f"{message} — ids: {', '.join(str(i) for i in ids)}"
        return message or None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail:
        return validation_errors(detail)
    return body.get("message")


def handle_response_error(resp: httpx.Response, *, resource: str = "Scenario") -> None:
    if resp.status_code == 404:
        detail = extract_detail(resp)
        print_error(detail or f"{resource} not found.")
        raise typer.Exit(code=EXIT_NOT_FOUND)
    if resp.status_code >= 400:
        detail = extract_detail(resp)
        print_error(detail or f"API error: {resp.status_code}")
        raise typer.Exit(code=EXIT_NETWORK_ERROR)


def page_items(body: Any) -> list[dict[str, Any]]:
    return body if isinstance(body, list) else body.get("items", body.get("results", []))


async def fetch_all_user_stories(
    client: ApiClient, app_id: str, params: dict[str, Any]
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    next_page = 1
    total: int | None = None
    while total is None or len(items) < total:
        resp = await client.get(
            base_path(app_id), params={**params, "page": next_page, "page_size": 100}
        )
        handle_response_error(resp)
        body = resp.json()
        batch = page_items(body)
        items.extend(batch)
        if isinstance(body, dict):
            total = body.get("total")
        if not batch or isinstance(body, list):
            break
        next_page += 1
    return items


def run_api_call[T](coro: Coroutine[Any, Any, T]) -> T:
    try:
        return asyncio.run(coro)
    except httpx.HTTPError as exc:
        print_error(format_network_error(exc))
        raise typer.Exit(code=EXIT_NETWORK_ERROR) from exc


def _criterion_label(criterion: CriterionVersionResponse) -> str:
    if not criterion.platform_overrides:
        return criterion.content
    platforms = ",".join(sorted(criterion.platform_overrides))
    return f"{criterion.content} [{platforms}*]"


def format_user_story_row(
    story: dict[str, Any],
    *,
    show_devices: bool = False,
    show_iap: bool = False,
    show_constraints: bool = False,
) -> list[str]:
    criteria_str = ""
    try:
        parsed = UserStoryDetailResponse.model_validate(story)
        criteria_str = "; ".join(_criterion_label(c) for c in parsed.acceptance_criteria)
    except Exception:  # noqa: BLE001
        pass
    row = [
        str(story.get("id", "")),
        story.get("name", ""),
        ", ".join(str(tag.get("name", "")) for tag in story.get("tags") or []),
        story.get("description", "") or "",
        criteria_str,
        format_bound_personas(story),
    ]
    if show_devices:
        count = effective_device_count(story)
        row.append(str(count) if count > 1 else "")
    if show_iap:
        row.append("yes" if requires_in_app_purchases(story) else "")
    if show_constraints:
        row.append(constraints_cell(story))
    return row


def extract_criteria_strings(story_data: dict[str, Any]) -> list[str]:
    """Extract plain-text criteria from a user-story response, handling all formats."""
    raw = story_data.get("acceptanceCriteria") or story_data.get("acceptance_criteria") or []
    return [
        item.get("content", "") if isinstance(item, dict) else str(item)
        for item in raw
        if (item.get("content") if isinstance(item, dict) else item)
    ]


def format_pagination_info(
    data: dict[str, Any],
    page: int,
    page_size: int,
) -> tuple[str, str | None]:
    try:
        parsed = UserStoryListResponse.model_validate(data)
        total, current_page, current_page_size = parsed.total, parsed.page, parsed.page_size
        item_count = len(parsed.items)
    except Exception:  # noqa: BLE001
        total = data.get("total", 0) if isinstance(data, dict) else 0
        current_page = data.get("page", page) if isinstance(data, dict) else page
        current_page_size = data.get("pageSize", page_size) if isinstance(data, dict) else page_size
        items = data.get("items", []) if isinstance(data, dict) else []
        item_count = len(items)

    total_pages = (
        max(1, (total + current_page_size - 1) // current_page_size) if current_page_size > 0 else 1
    )
    if not item_count:
        start = end = 0
    else:
        start = (current_page - 1) * current_page_size + 1
        end = min(start + item_count - 1, total)

    title = f"Scenarios (Page {current_page} of {total_pages}, showing {start}-{end} of {total})"

    tip = None
    if current_page < total_pages:
        next_page = current_page + 1
        tip = (
            f"\n💡 Tip: Use --page {next_page} to see more, or --all to fetch all {total} scenarios"
        )
    elif total > current_page_size and current_page_size < 100:
        tip = f"\n💡 Tip: Use --all to fetch all {total} user stories in one request"

    return title, tip

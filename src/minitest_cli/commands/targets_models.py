"""`minitest targets models`: the phone models of the workspace, the names `--model` takes."""

from collections import Counter
from typing import Annotated, Any

import typer

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.env_helpers import resolve_app_and_tenant
from minitest_cli.commands.run_helpers import handle_response_error, run_api_call
from minitest_cli.commands.user_story_helpers import get_app_flag, get_settings, is_json_mode
from minitest_cli.core.auth import require_auth
from minitest_cli.core.config import Settings
from minitest_cli.core.tenants import fetch_user_tenants, resolve_tenant_id
from minitest_cli.utils.output import output, print_info, print_table


async def _fetch_phones(settings: Settings, tenant: str | None) -> list[dict[str, Any]]:
    if tenant is None and (get_app_flag() or settings.app_id):
        tenant = (await resolve_app_and_tenant(settings, get_app_flag()))[1]
    elif tenant is None:
        tenant = resolve_tenant_id(settings, None, await fetch_user_tenants(settings))
    async with ApiClient(settings) as client:
        resp = await client.get(f"/api/v1/tenants/{tenant}/physical-devices/devices")
        handle_response_error(resp, resource="Physical devices")
        return resp.json().get("items", [])


def phone_models(phones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = Counter((p.get("model", ""), p.get("platform", "")) for p in phones)
    return [
        {"model": model, "platform": platform, "phones": count}
        for (model, platform), count in sorted(counts.items())
    ]


def list_models(
    tenant: Annotated[
        str | None,
        typer.Option("--tenant", help="Workspace ID; defaults to the --app's, else your only one."),
    ] = None,
) -> None:
    """List the workspace's phone models; limit a scenario or tag to one with --model."""
    settings = get_settings()
    require_auth(settings)
    models = phone_models(run_api_call(_fetch_phones(settings, tenant)))
    if is_json_mode():
        output(models, json_mode=True)
        return
    if not models:
        print_info("No physical phones in this workspace.")
        return
    rows = [[m["model"], m["platform"], str(m["phones"])] for m in models]
    print_table(["Model", "Platform", "Phones"], rows, title="Phone models")

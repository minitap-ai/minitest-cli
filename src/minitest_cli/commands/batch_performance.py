"""Performance warning counts of a batch, read from its snapshot (null when not monitored)."""

from typing import Any

from minitest_cli.api.client import ApiClient
from minitest_cli.commands.batch_helpers import batches_base_path
from minitest_cli.models.batch import BatchResponse
from minitest_cli.models.batch_snapshot import BatchSnapshot
from minitest_cli.models.target_labels import target_display_label


async def fetch_perf_counts(client: ApiClient, app_id: str, batch_id: str) -> BatchSnapshot | None:
    """The counts are extra information: a snapshot that fails to load must not fail the command."""
    resp = await client.get(f"{batches_base_path(app_id)}/{batch_id}/snapshot")
    if resp.status_code != 200:
        return None
    snapshot = BatchSnapshot.model_validate(resp.json())
    monitored = any(t.perf_warning_count is not None for t in snapshot.targets)
    return snapshot if monitored else None


def counts_by_story_run(snapshot: BatchSnapshot) -> dict[str, int]:
    counts: dict[str, int] = {}
    for srp in (srp for t in snapshot.targets for srp in t.srps):
        if srp.perf_warning_count is not None:
            counts[srp.story_run_id] = counts.get(srp.story_run_id, 0) + srp.perf_warning_count
    return counts


def add_perf_counts(payload: dict[str, Any], snapshot: BatchSnapshot) -> None:
    """Set ``perfWarningCount`` on each target and story-run platform of a batch JSON payload."""
    by_target = {t.batch_target_id: t.perf_warning_count for t in snapshot.targets}
    by_srp = {srp.srp_id: srp.perf_warning_count for t in snapshot.targets for srp in t.srps}
    for target in payload.get("targets", []):
        target["perfWarningCount"] = by_target.get(target["id"])
    for run in payload.get("storyRuns", []):
        for platform in run.get("platforms", []):
            platform["perfWarningCount"] = by_srp.get(platform.get("srpId") or "")


def perf_target_lines(batch: BatchResponse, snapshot: BatchSnapshot) -> list[str]:
    by_target = {t.batch_target_id: t.perf_warning_count for t in snapshot.targets}
    lines = []
    for target in batch.targets:
        count = by_target.get(target.id)
        if count is not None:
            noun = "performance warning" if count == 1 else "performance warnings"
            lines.append(f"  {target_display_label(target)}: {count} {noun}")
    return lines

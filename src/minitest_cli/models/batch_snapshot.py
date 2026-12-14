"""The slice of GET /batches/{id}/snapshot the CLI reads: performance warning counts."""

from minitest_cli.models.base import CamelModel


class SnapshotSrp(CamelModel):
    srp_id: str
    story_run_id: str
    perf_warning_count: int | None = None


class SnapshotTarget(CamelModel):
    batch_target_id: str
    perf_warning_count: int | None = None
    srps: list[SnapshotSrp] = []


class BatchSnapshot(CamelModel):
    targets: list[SnapshotTarget] = []

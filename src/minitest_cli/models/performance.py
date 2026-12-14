"""The app's CPU and memory during one platform lane, and its performance warnings."""

from datetime import datetime

from minitest_cli.models.base import CamelModel


class PerformanceSample(CamelModel):
    t_video_s: float
    t_real_s: float
    # % of one core (above 100 on several cores); null where CPU is not measured (emulators).
    cpu_pct: float | None = None
    mem_mb: float


class PerformanceWarning(CamelModel):
    id: str
    story_run_platform_id: str
    metric: str
    rule: str
    from_real_s: float
    to_real_s: float
    from_video_s: float
    to_video_s: float
    criterion_id: str | None = None
    value: float
    unit: str
    baseline_value: float | None = None
    baseline_build: str | None = None


class PerformanceLimits(CamelModel):
    cpu: float | None = None
    memory: float | None = None


class PerformanceBaseline(CamelModel):
    build: str | None = None
    samples: list[PerformanceSample] = []


class Performance(CamelModel):
    device_kind: str
    metrics: list[str] = []
    sample_interval_s: float
    limits: PerformanceLimits = PerformanceLimits()
    samples: list[PerformanceSample] = []
    warnings: list[PerformanceWarning] = []
    baseline: PerformanceBaseline | None = None
    deleted_at: datetime | None = None
    retention_days: int | None = None

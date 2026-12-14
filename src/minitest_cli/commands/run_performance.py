"""The "Performance" section of a scenario run: peaks and warnings per platform."""

from collections.abc import Callable

from minitest_cli.models.performance import Performance, PerformanceWarning
from minitest_cli.models.story_run import PlatformRun, StoryRunResponse

_RULES = {
    "cpu_pinned": "CPU pinned",
    "memory_growing": "Memory kept growing",
    "memory_before_crash": "Memory near the crash",
}
_DEVICE_KINDS = {"physical": "physical device"}
_CRITERION_WIDTH = 60


def perf_warning_count(run: StoryRunResponse) -> int:
    return sum(len(p.performance.warnings) for p in run.platforms if p.performance)


def _clock(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}:{secs:02d}"


def _amount(value: float, unit: str) -> str:
    return f"{value:.0f}%" if unit == "%" else f"{value:.0f} {unit}"


def _measure(rule: str, value: float, unit: str) -> str:
    # memory_growing carries the growth over the run; the other rules carry a peak.
    if rule == "memory_growing":
        return f"+{_amount(value, unit)}"
    return f"peak {_amount(value, unit)}"


def _criterion_labels(run: StoryRunResponse) -> dict[str, str]:
    labels: dict[str, str] = {}
    for result in run.results:
        if not result.content:
            continue
        text = result.content.strip().splitlines()[0]
        if len(text) > _CRITERION_WIDTH:
            text = text[: _CRITERION_WIDTH - 1] + "…"
        labels.setdefault(result.criterion_version_id, text)
        if result.criterion_id:
            labels.setdefault(result.criterion_id, text)
    return labels


def _rule(warning: PerformanceWarning, perf: Performance) -> str:
    name = _RULES.get(warning.rule, warning.rule.replace("_", " ").capitalize())
    if warning.rule == "cpu_pinned" and perf.limits.cpu is not None:
        return f"{name} above {perf.limits.cpu:.0f}%"
    return name


def warning_line(warning: PerformanceWarning, perf: Performance, criteria: dict[str, str]) -> str:
    parts = [
        f"{_rule(warning, perf)}: {_measure(warning.rule, warning.value, warning.unit)}"
        f" from {_clock(warning.from_real_s)} to {_clock(warning.to_real_s)} (real time)"
    ]
    label = criteria.get(warning.criterion_id or "")
    if label:
        parts.append(f'during "{label}"')
    if warning.baseline_value is not None:
        build = warning.baseline_build or "the previous build"
        baseline = _measure(warning.rule, warning.baseline_value, warning.unit)
        parts.append(f"{baseline} on {build}")
    return " · ".join(parts)


def summary_line(perf: Performance) -> str:
    if perf.device_kind == "emulator":
        parts = ["emulator: memory only (emulator estimate)"]
    else:
        parts = [_DEVICE_KINDS.get(perf.device_kind, perf.device_kind)]
    if perf.deleted_at is not None:
        parts.append(f"samples deleted by retention on {perf.deleted_at:%Y-%m-%d}")
    cpu = [s.cpu_pct for s in perf.samples if s.cpu_pct is not None]
    if cpu:
        parts.append(f"peak CPU {max(cpu):.0f}%")
    if perf.samples:
        parts.append(f"peak memory {max(s.mem_mb for s in perf.samples):.0f} MB")
    count = len(perf.warnings)
    parts.append(f"{count} warning" if count == 1 else f"{count} warnings")
    return " · ".join(parts)


def performance_lines(run: StoryRunResponse, label: Callable[[PlatformRun], str]) -> list[str]:
    """One summary line per measured platform, then one line per warning."""
    measured = [(p, p.performance) for p in run.platforms if p.performance is not None]
    if not measured:
        return []
    criteria = _criterion_labels(run)
    lines = ["Performance (warnings never change the verdict):"]
    for platform, perf in measured:
        lines.append(f"  {label(platform)}: {summary_line(perf)}")
        lines.extend(f"    ⚠ {warning_line(w, perf, criteria)}" for w in perf.warnings)
    return lines

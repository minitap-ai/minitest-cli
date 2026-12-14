"""The Performance section of `minitest run status`, shaped like real dev story runs."""

import json

from minitest_cli.commands.run_display import display_run_result
from minitest_cli.models.story_run import StoryRunResponse

_SRP = "86b6c72c-cbf8-453f-803f-191cbb2a8248"
_CRITERION = "6ba858b3-b715-4714-a485-8d0f3efc84ea"


def _warning(rule: str, metric: str, value: float, unit: str, **extra: object) -> dict:
    return {
        "id": f"{rule}-1",
        "storyRunPlatformId": _SRP,
        "metric": metric,
        "rule": rule,
        "fromRealS": 213.4,
        "toRealS": 229.9,
        "fromVideoS": 100.0,
        "toVideoS": 110.0,
        "criterionId": None,
        "value": value,
        "unit": unit,
        "baselineValue": None,
        "baselineBuild": None,
        **extra,
    }


_PHYSICAL = {
    "deviceKind": "physical",
    "metrics": ["cpu", "memory"],
    "sampleIntervalS": 2.0,
    "limits": {"cpu": 80.0, "memory": None},
    "samples": [
        {"tVideoS": 2.5, "tRealS": 2.5, "cpuPct": 0.0, "memMb": 70.6},
        {"tVideoS": 6.9, "tRealS": 6.9, "cpuPct": 501.2, "memMb": 1081.4},
        {"tVideoS": 9.0, "tRealS": 9.0, "cpuPct": None, "memMb": 300.0},
    ],
    "warnings": [
        _warning("cpu_pinned", "cpu", 254.2, "%", criterionId=_CRITERION),
        _warning(
            "memory_growing", "memory", 620.3, "MB", baselineValue=12.0, baselineBuild="4.12.2"
        ),
    ],
    "baseline": None,
    "deletedAt": None,
    "retentionDays": 90,
}

_EMULATOR = {
    "deviceKind": "emulator",
    "metrics": ["memory"],
    "sampleIntervalS": 2.0,
    "limits": {"cpu": None, "memory": None},
    "samples": [{"tVideoS": 0.3, "tRealS": 2.0, "cpuPct": None, "memMb": 58.6}],
    "warnings": [],
    "baseline": None,
    "deletedAt": None,
    "retentionDays": 90,
}


def _run(performance: dict | None) -> StoryRunResponse:
    return StoryRunResponse.model_validate(
        {
            "id": "91dd8e30-974d-41b1-9b0e-e038b3d21023",
            "userStoryId": "us-1",
            "platforms": [
                {
                    "platform": "android",
                    "srpId": _SRP,
                    "label": "Pixel 6a · Android 16",
                    "executionState": "completed",
                    "verdict": "passed",
                    "performance": performance,
                }
            ],
            "createdAt": "2026-12-11T18:11:00Z",
            "results": [
                {
                    "id": "r1",
                    "storyRunId": "91dd8e30-974d-41b1-9b0e-e038b3d21023",
                    "criterionVersionId": "4ba1dba9-ecb0-4c8c-a978-90efe08de825",
                    "criterionId": _CRITERION,
                    "platform": "android",
                    "srpId": _SRP,
                    "success": True,
                    "content": "The New York Times front page loads in Chrome",
                    "createdAt": "2026-12-11T18:20:00Z",
                }
            ],
        }
    )


def _human(capsys, performance: dict | None) -> str:
    display_run_result(_run(performance), json_mode=False)
    captured = capsys.readouterr()
    return captured.out + captured.err


class TestPerformanceSection:
    def test_physical_lane_shows_peaks_and_one_line_per_warning(self, capsys) -> None:
        output = _human(capsys, _PHYSICAL)

        assert "completed · 2 performance warnings" in output
        assert (
            "Pixel 6a · Android 16: physical device · peak CPU 501% · peak memory 1081 MB" in output
        )
        assert (
            "⚠ CPU pinned above 80%: peak 254% from 3:33 to 3:49 (real time)"
            ' · during "The New York Times front page loads in Chrome"'
        ) in output
        assert (
            "⚠ Memory kept growing: +620 MB from 3:33 to 3:49 (real time) · +12 MB on 4.12.2"
            in output
        )
        assert "All acceptance criteria passed." in output

    def test_emulator_lane_says_memory_only(self, capsys) -> None:
        output = _human(capsys, _EMULATOR)

        assert (
            "emulator: memory only (emulator estimate) · peak memory 59 MB · 0 warnings" in output
        )
        assert "peak CPU" not in output
        assert "performance warning" not in output

    def test_unmeasured_lane_shows_nothing(self, capsys) -> None:
        assert "Performance" not in _human(capsys, None)

    def test_retention_deleted_samples_are_dated(self, capsys) -> None:
        deleted = {**_PHYSICAL, "samples": [], "warnings": [], "deletedAt": "2027-03-11T00:00:00Z"}

        output = _human(capsys, deleted)

        assert "physical device · samples deleted by retention on 2027-03-11 · 0 warnings" in output


class TestPerformanceJson:
    def test_json_carries_the_performance_object_as_returned(self, capsys) -> None:
        display_run_result(_run(_PHYSICAL), json_mode=True)

        platform = json.loads(capsys.readouterr().out)["platforms"][0]
        assert platform["performance"] == _PHYSICAL

    def test_json_keeps_null_when_not_measured(self, capsys) -> None:
        display_run_result(_run(None), json_mode=True)

        assert json.loads(capsys.readouterr().out)["platforms"][0]["performance"] is None

"""The TV targets a batch request may carry: Android TV, the Apple TV and Vega simulators."""

import pytest
from pydantic import ValidationError

from minitest_cli.models.targets import BatchTarget


class TestTvBatchTarget:
    @pytest.mark.parametrize("platform", ["android", "ios", "vega"])
    def test_a_cloud_tv_is_valid_on_every_tv_platform(self, platform):
        target = BatchTarget(platform=platform, build_id="b", device_type="tv")

        assert target.model_dump(by_alias=True, exclude_none=True) == {
            "platform": platform,
            "buildId": "b",
            "deviceType": "tv",
        }

    @pytest.mark.parametrize("device_type", [None, "phone", "tablet"])
    def test_vega_is_a_tv_only(self, device_type):
        with pytest.raises(ValidationError, match="Vega targets need deviceType tv"):
            BatchTarget(platform="vega", build_id="b", device_type=device_type)

    @pytest.mark.parametrize("platform", ["ios", "vega"])
    def test_apple_tv_and_vega_have_no_physical_lane(self, platform):
        with pytest.raises(ValidationError, match="only supported for native cloud targets"):
            BatchTarget(platform=platform, build_id="b", device_type="tv", backend="physical")

    def test_a_web_tv_is_refused(self):
        with pytest.raises(ValidationError, match="only supported for native cloud targets"):
            BatchTarget(platform="web", device_type="tv")

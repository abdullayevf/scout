"""Regression: Yandex Router /v2/route exposes duration only at
route.legs[].steps[].duration. The old code read legs[0]['duration'] (which
never exists) → always 0 → silent haversine fallback → identical/huge values."""

from apps.shared.geo.yandex import _total_duration_seconds


def test_sums_step_durations_across_legs():
    data = {
        "route": {
            "legs": [
                {"steps": [{"duration": 120.0}, {"duration": 60.5}]},
                {"steps": [{"duration": 300.0}]},
            ]
        }
    }
    assert _total_duration_seconds(data) == 480.5


def test_duration_as_value_dict():
    data = {"route": {"legs": [{"steps": [{"duration": {"value": 600}}]}]}}
    assert _total_duration_seconds(data) == 600.0


def test_falls_back_to_leg_level_duration():
    data = {"route": {"legs": [{"duration": 900}]}}
    assert _total_duration_seconds(data) == 900.0


def test_empty_response_is_zero():
    assert _total_duration_seconds({}) == 0.0
    assert _total_duration_seconds({"route": {"legs": []}}) == 0.0

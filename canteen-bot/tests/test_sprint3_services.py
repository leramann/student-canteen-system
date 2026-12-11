from datetime import datetime, timezone

import pytest

from sprint2_services import ValidationError
from sprint3_services import compare_hourly_forecast_to_baseline, validate_pickup_time


def test_pickup_datetime_is_validated_and_normalized_to_utc():
    now = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)

    result = validate_pickup_time(
        "2026-12-03T10:15:00+03:00",
        now=now,
        opening_time="07:00",
        closing_time="19:00",
    )

    assert result == datetime(2026, 12, 3, 7, 15)


@pytest.mark.parametrize(
    "pickup_at, expected_message",
    [
        ("not-a-date", "неверном формате"),
        ("2026-12-03T08:00:00+03:00", "будущем"),
        ("2026-12-03T20:00:00+03:00", "Самовывоз доступен"),
    ],
)
def test_pickup_datetime_rejects_bad_past_or_closed_time(pickup_at, expected_message):
    now = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)

    with pytest.raises(ValidationError, match=expected_message):
        validate_pickup_time(pickup_at, now=now)


def test_pickup_time_is_optional_for_legacy_clients():
    assert validate_pickup_time(None) is None


@pytest.mark.parametrize("pickup_at", ["", "x" * 65, 123])
def test_pickup_time_rejects_empty_oversized_or_non_text_values(pickup_at):
    with pytest.raises(ValidationError):
        validate_pickup_time(pickup_at)


def test_pickup_time_accepts_local_datetime_without_explicit_offset():
    now = datetime(2026, 12, 3, 6, 0)  # naive `now` is interpreted as UTC

    result = validate_pickup_time("2026-12-03T10:15:00", now=now)

    assert result == datetime(2026, 12, 3, 7, 15)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"timezone_name": "Invalid/Timezone"},
        {"opening_time": "bad"},
        {"opening_time": "20:00", "closing_time": "19:00"},
    ],
)
def test_pickup_time_rejects_invalid_canteen_configuration(kwargs):
    with pytest.raises(ValidationError):
        validate_pickup_time("2026-12-04T10:00:00+03:00", **kwargs)


def test_hourly_model_is_compared_to_global_mean_baseline():
    rows = [
        {"hour": 10, "minutes": 11},
        {"hour": 10, "minutes": 10},
        {"hour": 10, "minutes": 10},
        {"hour": 11, "minutes": 100},
        {"hour": 11, "minutes": 100},
    ]

    result = compare_hourly_forecast_to_baseline(rows)

    assert result["model_mae_minutes"] is not None
    assert result["baseline_mae_minutes"] is not None
    assert result["beats_baseline"] is True


def test_forecast_comparison_reports_missing_history():
    result = compare_hourly_forecast_to_baseline([])

    assert result["samples"] == 0
    assert result["model_mae_minutes"] is None
    assert result["baseline_mae_minutes"] is None
    assert result["beats_baseline"] is False


@pytest.mark.parametrize(
    "rows",
    [
        [{"hour": 24, "minutes": 5}],
        [{"hour": 8, "minutes": -1}],
        [{"hour": "bad", "minutes": 5}],
        [{"hour": 8}],
    ],
)
def test_forecast_comparison_rejects_invalid_observations(rows):
    with pytest.raises(ValidationError):
        compare_hourly_forecast_to_baseline(rows)


def test_single_forecast_observation_has_no_validation_metric():
    result = compare_hourly_forecast_to_baseline([{"hour": 8, "minutes": 5}])

    assert result["samples"] == 1
    assert result["model_mae_minutes"] is None
    assert result["baseline_mae_minutes"] is None

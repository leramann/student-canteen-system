"""Backend validation and evaluation helpers for Sprint 3."""

from __future__ import annotations

from datetime import datetime, time, timezone
from statistics import fmean
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sprint2_services import ValidationError, mean_absolute_error


def _parse_clock(value: str, field_name: str) -> time:
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Некорректное время {field_name}; используйте ЧЧ:ММ") from exc


def validate_pickup_time(
    raw_value: Any,
    *,
    now: datetime | None = None,
    timezone_name: str = "Europe/Moscow",
    opening_time: str = "07:00",
    closing_time: str = "19:00",
) -> datetime | None:
    """Validate ISO pickup datetime; return a UTC-naive value for MySQL DATETIME.

    `None` is accepted temporarily for older clients that do not send a pickup time.
    New Telegram FSM clients should always send an ISO 8601 datetime.
    """
    if raw_value is None:
        return None
    if not isinstance(raw_value, str) or not raw_value.strip() or len(raw_value) > 64:
        raise ValidationError("Укажите время самовывоза в формате ISO 8601")
    try:
        local_zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationError("Некорректно настроен часовой пояс столовой") from exc

    try:
        requested = datetime.fromisoformat(raw_value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError("Время самовывоза указано в неверном формате") from exc
    if requested.tzinfo is None:
        requested = requested.replace(tzinfo=local_zone)
    local_requested = requested.astimezone(local_zone)

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if local_requested <= current.astimezone(local_zone):
        raise ValidationError("Время самовывоза должно быть в будущем")

    opens = _parse_clock(opening_time, "открытия")
    closes = _parse_clock(closing_time, "закрытия")
    if opens >= closes:
        raise ValidationError("Время открытия должно быть раньше времени закрытия")
    if not opens <= local_requested.timetz().replace(tzinfo=None) < closes:
        raise ValidationError(
            f"Самовывоз доступен с {opens.strftime('%H:%M')} до {closes.strftime('%H:%M')}"
        )

    return local_requested.astimezone(timezone.utc).replace(tzinfo=None)


def compare_hourly_forecast_to_baseline(
    observations: Iterable[Mapping[str, Any]],
) -> dict[str, float | int | bool | None]:
    """Compare leave-one-out same-hour prediction with a global-mean baseline."""
    rows: list[dict[str, float | int]] = []
    for row in observations:
        try:
            hour = int(row["hour"])
            minutes = float(row["minutes"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Некорректные данные для сравнения прогноза") from exc
        if not 0 <= hour <= 23 or minutes < 0:
            raise ValidationError("Час или время ожидания вне допустимого диапазона")
        rows.append({"hour": hour, "minutes": minutes})

    model_actual: list[float] = []
    model_predicted: list[float] = []
    baseline_actual: list[float] = []
    baseline_predicted: list[float] = []
    for index, observation in enumerate(rows):
        # The API fetches newest first, so only older observations are used as history.
        history = rows[index + 1:]
        if not history:
            continue
        same_hour = [entry["minutes"] for entry in history if entry["hour"] == observation["hour"]]
        model_value = fmean(same_hour) if same_hour else fmean(entry["minutes"] for entry in history)
        baseline_value = fmean(entry["minutes"] for entry in history)
        model_actual.append(observation["minutes"])
        model_predicted.append(model_value)
        baseline_actual.append(observation["minutes"])
        baseline_predicted.append(baseline_value)

    if not model_actual:
        return {
            "samples": len(rows),
            "model_mae_minutes": None,
            "baseline_mae_minutes": None,
            "beats_baseline": False,
        }
    model_mae = mean_absolute_error(model_actual, model_predicted)
    baseline_mae = mean_absolute_error(baseline_actual, baseline_predicted)
    return {
        "samples": len(model_actual),
        "model_mae_minutes": model_mae,
        "baseline_mae_minutes": baseline_mae,
        "beats_baseline": model_mae < baseline_mae,
    }

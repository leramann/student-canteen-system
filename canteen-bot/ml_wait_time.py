"""Random-forest wait-time model for the canteen's real order history.

The model is deliberately separate from ``ai_service``: that module serves
food recommendations and remains part of the existing application contract.
"""

from __future__ import annotations

from datetime import datetime
from math import sqrt
from statistics import fmean
from typing import Any, Mapping, Sequence

from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import train_test_split


MIN_TRAINING_SAMPLES = 10


def _features(record: Mapping[str, Any]) -> list[float]:
    created_at = record["created_at"]
    if not isinstance(created_at, datetime):
        raise ValueError("created_at должен быть datetime")
    return [
        float(created_at.hour),
        float(created_at.minute),
        float(created_at.weekday()),
        float(record.get("active_orders", 0)),
        float(record.get("items_count", 1)),
    ]


class WaitTimePredictor:
    """Predict preparation wait and compare it with a same-hour mean baseline."""

    def __init__(self) -> None:
        self.model: RandomForestRegressor | None = None
        self.is_trained = False
        self.global_average: float | None = None
        self.hourly_averages: dict[int, float] = {}
        self.hourly_queue_averages: dict[int, float] = {}
        self.metrics: dict[str, float | int | None] = {
            "samples": 0,
            "baseline_mae": None,
            "baseline_rmse": None,
            "ml_mae": None,
            "ml_rmse": None,
        }

    def train(self, completed_orders: Sequence[Mapping[str, Any]]) -> dict[str, float | int | None]:
        rows: list[Mapping[str, Any]] = []
        for order in completed_orders:
            try:
                wait = float(order["actual_wait_minutes"])
                _features(order)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Некорректная запись истории ожидания") from exc
            if wait < 0:
                raise ValueError("Время ожидания не может быть отрицательным")
            rows.append(order)

        self.model = None
        self.is_trained = False
        self.hourly_averages.clear()
        self.hourly_queue_averages.clear()
        self.global_average = fmean(float(row["actual_wait_minutes"]) for row in rows) if rows else None
        self.metrics = {
            "samples": len(rows),
            "baseline_mae": None,
            "baseline_rmse": None,
            "ml_mae": None,
            "ml_rmse": None,
        }
        if not rows:
            return self.metrics

        grouped: dict[int, list[float]] = {}
        queue_grouped: dict[int, list[float]] = {}
        for row in rows:
            hour = row["created_at"].hour
            grouped.setdefault(hour, []).append(float(row["actual_wait_minutes"]))
            queue_grouped.setdefault(hour, []).append(float(row.get("active_orders", 0)))
        self.hourly_averages = {hour: fmean(values) for hour, values in grouped.items()}
        self.hourly_queue_averages = {hour: fmean(values) for hour, values in queue_grouped.items()}

        if len(rows) < MIN_TRAINING_SAMPLES:
            return self.metrics

        features = [_features(row) for row in rows]
        targets = [float(row["actual_wait_minutes"]) for row in rows]
        x_train, x_test, y_train, y_test = train_test_split(
            features, targets, test_size=0.2, random_state=42
        )

        train_hour_values: dict[int, list[float]] = {}
        for feature, target in zip(x_train, y_train):
            train_hour_values.setdefault(int(feature[0]), []).append(target)
        global_train_average = fmean(y_train)
        baseline_predictions = [
            fmean(train_hour_values.get(int(feature[0]), [global_train_average]))
            for feature in x_test
        ]

        model = RandomForestRegressor(n_estimators=60, max_depth=8, random_state=42)
        model.fit(x_train, y_train)
        ml_predictions = [float(value) for value in model.predict(x_test)]
        baseline_mae = round(float(mean_absolute_error(y_test, baseline_predictions)), 2)
        baseline_rmse = round(sqrt(float(mean_squared_error(y_test, baseline_predictions))), 2)
        ml_mae = round(float(mean_absolute_error(y_test, ml_predictions)), 2)
        ml_rmse = round(sqrt(float(mean_squared_error(y_test, ml_predictions))), 2)

        model.fit(features, targets)
        self.model = model
        self.is_trained = True
        self.metrics = {
            "samples": len(rows),
            "baseline_mae": baseline_mae,
            "baseline_rmse": baseline_rmse,
            "ml_mae": ml_mae,
            "ml_rmse": ml_rmse,
        }
        return self.metrics

    def predict(
        self,
        order_time: datetime | None = None,
        *,
        active_orders: int | None = None,
        items_count: int = 1,
    ) -> int | None:
        dt = order_time or datetime.now()
        queue = active_orders
        if queue is None:
            queue = round(self.hourly_queue_averages.get(dt.hour, 0))
        if self.model is not None and self.is_trained:
            prediction = float(self.model.predict([[
                float(dt.hour), float(dt.minute), float(dt.weekday()),
                float(queue), float(items_count),
            ]])[0])
        elif self.global_average is not None:
            prediction = self.hourly_averages.get(dt.hour, self.global_average)
        else:
            return None
        return max(1, round(prediction))

    def format_prediction(
        self,
        order_time: datetime | None = None,
        *,
        active_orders: int | None = None,
        items_count: int = 1,
    ) -> str:
        minutes = self.predict(order_time, active_orders=active_orders, items_count=items_count)
        return f"ожидание ~{minutes} мин" if minutes is not None else "очередь неизвестна"

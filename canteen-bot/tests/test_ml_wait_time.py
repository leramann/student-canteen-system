from datetime import datetime, timedelta

import pytest

from ml_wait_time import WaitTimePredictor
from history import evaluate_ml, report_history


def _orders(count=40):
    start = datetime(2026, 12, 1, 9, 0)
    rows = []
    for index in range(count):
        created_at = start + timedelta(hours=index % 9, days=index // 9, minutes=(index * 7) % 60)
        active_orders = index % 12
        items_count = 1 + index % 3
        rows.append({
            "created_at": created_at,
            "active_orders": active_orders,
            "items_count": items_count,
            "actual_wait_minutes": 3 + active_orders * 1.2 + items_count * 0.8,
        })
    return rows


def test_empty_history_has_no_prediction_or_fabricated_metric():
    predictor = WaitTimePredictor()

    metrics = predictor.train([])

    assert predictor.predict() is None
    assert predictor.format_prediction() == "очередь неизвестна"
    assert metrics["samples"] == 0
    assert metrics["ml_mae"] is None
    assert metrics["baseline_mae"] is None


def test_small_history_uses_hourly_average_until_ml_threshold():
    predictor = WaitTimePredictor()
    rows = _orders(4)

    metrics = predictor.train(rows)

    assert not predictor.is_trained
    assert metrics["samples"] == 4
    assert predictor.predict(rows[0]["created_at"], active_orders=2) == round(
        predictor.hourly_averages[rows[0]["created_at"].hour]
    )


def test_random_forest_trains_and_reports_comparable_metrics():
    predictor = WaitTimePredictor()

    metrics = predictor.train(_orders())

    assert predictor.is_trained
    assert metrics["samples"] == 40
    assert metrics["ml_mae"] >= 0
    assert metrics["baseline_mae"] >= 0
    assert metrics["ml_rmse"] >= 0
    assert metrics["baseline_rmse"] >= 0
    assert predictor.predict(datetime(2026, 12, 8, 13, 30), active_orders=8, items_count=2) >= 1


@pytest.mark.parametrize(
    "row",
    [
        {"created_at": "2026-12-01T09:00", "actual_wait_minutes": 10},
        {"created_at": datetime(2026, 12, 1), "actual_wait_minutes": -1},
    ],
)
def test_invalid_training_rows_are_rejected(row):
    with pytest.raises(ValueError):
        WaitTimePredictor().train([row])


def test_history_reader_maps_real_ready_order_rows_without_writes(monkeypatch):
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, statement):
            assert "SELECT" in statement
            assert "DELETE" not in statement

        def fetchall(self):
            return [{
                "order_id": 11,
                "created_at": datetime(2026, 12, 1, 12, 30),
                "wait_minutes": 17,
                "active_orders": 4,
                "items_count": 2,
            }]

    class Connection:
        committed = False

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def cursor(self):
            return Cursor()

    connection = Connection()
    monkeypatch.setattr(report_history, "_db_connect", lambda: connection)

    result = report_history.load_completed_orders()

    assert result == [{
        "order_id": 11,
        "created_at": datetime(2026, 12, 1, 12, 30),
        "actual_wait_minutes": 17.0,
        "active_orders": 4,
        "items_count": 2,
    }]
    assert connection.committed is False


def test_history_evaluation_does_not_invent_metrics_when_history_is_small(monkeypatch, capsys):
    monkeypatch.setattr(evaluate_ml, "load_completed_orders", lambda: _orders(3))

    metrics = evaluate_ml.run_evaluation()

    assert metrics["samples"] == 3
    assert metrics["ml_mae"] is None
    assert "недостаточно истории" in capsys.readouterr().out

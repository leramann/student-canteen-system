import random
from datetime import datetime, timedelta
from ai_service import WaitTimePredictor


def _make_sample_orders(n: int = 200):
    rnd = random.Random(42)
    base = datetime(2026, 12, 1, 9, 0)
    orders = []
    for i in range(n):
        hour = 13 if i % 2 == 0 else 16
        dt = base.replace(hour=hour) + timedelta(days=i % 5)
        active = rnd.randint(8, 14) if hour == 13 else rnd.randint(0, 2)
        items = rnd.randint(1, 3)
        wait = 2.0 + active * 1.5 + items * 0.8
        orders.append({
            "created_at": dt,
            "active_orders": active,
            "items_count": items,
            "actual_wait_minutes": wait,
        })
    return orders


def test_untrained_model_fallback():
    predictor = WaitTimePredictor()
    assert predictor.predict() is None
    assert predictor.format_prediction() == "очередь неизвестна"


def test_ml_beats_baseline():
    predictor = WaitTimePredictor()
    metrics = predictor.train(_make_sample_orders(300))

    assert predictor.is_trained is True
    assert metrics["ml_mae"] < metrics["baseline_mae"]
    assert metrics["ml_rmse"] < metrics["baseline_rmse"]


def test_forecast_format_and_freer_slot():
    predictor = WaitTimePredictor()
    predictor.train(_make_sample_orders(300))

    peak_dt = datetime(2026, 12, 7, 13, 0)
    forecast = predictor.format_prediction(order_time=peak_dt, active_orders=12, items_count=2)

    assert "сейчас ~" in forecast
    assert "мин" in forecast
    assert "свободнее в" in forecast

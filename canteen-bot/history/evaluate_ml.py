"""Evaluate the wait-time model on completed orders in the configured database."""

from history.report_history import load_completed_orders
from ml_wait_time import WaitTimePredictor


def run_evaluation() -> dict:
    history = load_completed_orders()
    predictor = WaitTimePredictor()
    metrics = predictor.train(history)

    print("ОЦЕНКА ПРОГНОЗА ВРЕМЕНИ ОЖИДАНИЯ")
    print(f"Завершённых заказов в выборке: {len(history)}")
    if not predictor.is_trained:
        print("Для обучения RandomForest пока недостаточно истории (нужно не менее 10 заказов).")
        return metrics

    print(f"Бейзлайн по часу: MAE {metrics['baseline_mae']} мин; RMSE {metrics['baseline_rmse']} мин")
    print(f"RandomForest: MAE {metrics['ml_mae']} мин; RMSE {metrics['ml_rmse']} мин")
    print(f"Сравнение: {'модель лучше' if metrics['ml_mae'] < metrics['baseline_mae'] else 'бейзлайн не хуже'}")
    return metrics


if __name__ == "__main__":
    run_evaluation()

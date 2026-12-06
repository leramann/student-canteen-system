from datetime import datetime, timedelta
from typing import List, Dict, Optional
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import train_test_split


class WaitTimePredictor:
    def __init__(self):
        # Наивный бейзлайн (среднее по часу) — нужен для сравнения метрик по ТЗ
        self.hourly_averages: Dict[int, float] = {}
        self.hourly_queue_averages: Dict[int, float] = {}
        self.global_average: float = 10.0

        # Основная ML-модель
        self.model: Optional[RandomForestRegressor] = None
        self.is_trained: bool = False

        # Метрики для отчёта на демо и в README
        self.metrics: Dict[str, float] = {}

    def _extract_features(self, dt: datetime, active_orders: int = 2, items_count: int = 1) -> List[float]:
        """Формирует вектор признаков (фичей) для модели."""
        return [
            float(dt.hour),
            float(dt.minute),
            float(dt.weekday()),
            float(active_orders),
            float(items_count),
        ]

    def train(self, completed_orders: List[Dict]) -> Dict[str, float]:
        """
        Обучает ML-модель и наивный бейзлайн на истории заказов,
        считает MAE и RMSE на тестовой выборке (20%) и возвращает словарь метрик.

        Формат элемента completed_orders:
        {
            'created_at': datetime,
            'actual_wait_minutes': float,
            'active_orders': int (опционально),
            'items_count': int (опционально)
        }
        """
        if not completed_orders or len(completed_orders) < 10:
            self.is_trained = False
            self.metrics = {"baseline_mae": 0.0, "ml_mae": 0.0, "baseline_rmse": 0.0, "ml_rmse": 0.0}
            return self.metrics

        X = []
        y = []
        hourly_queues: Dict[int, List[int]] = {}

        for order in completed_orders:
            dt = order["created_at"]
            wait_time = float(order["actual_wait_minutes"])
            active_orders = int(order.get("active_orders", 2))
            items_count = int(order.get("items_count", 1))

            X.append(self._extract_features(dt, active_orders, items_count))
            y.append(wait_time)
            hourly_queues.setdefault(dt.hour, []).append(active_orders)

        X_arr = np.array(X)
        y_arr = np.array(y)

        # Сохраняем среднюю загрузку по часам для прогноза будущих слотов
        for h, q_list in hourly_queues.items():
            self.hourly_queue_averages[h] = sum(q_list) / len(q_list)

        # Делим выборку на train (80%) и test (20%) для честной оценки метрик
        X_train, X_test, y_train, y_test = train_test_split(
            X_arr, y_arr, test_size=0.2, random_state=42
        )

        # 1. Обучаем наивный бейзлайн ("среднее по часу") на train
        hourly_data: Dict[int, List[float]] = {}
        for row, target in zip(X_train, y_train):
            hour = int(row[0])
            hourly_data.setdefault(hour, []).append(float(target))

        self.global_average = float(np.mean(y_train))
        for hour, times in hourly_data.items():
            self.hourly_averages[hour] = sum(times) / len(times)

        baseline_preds = [
            self.hourly_averages.get(int(row[0]), self.global_average)
            for row in X_test
        ]

        # 2. Обучаем ML-модель (RandomForestRegressor) на train
        rf = RandomForestRegressor(n_estimators=60, max_depth=8, random_state=42)
        rf.fit(X_train, y_train)
        ml_preds = rf.predict(X_test)

        # 3. Считаем метрики MAE и RMSE
        baseline_mae = round(float(mean_absolute_error(y_test, baseline_preds)), 2)
        baseline_rmse = round(float(root_mean_squared_error(y_test, baseline_preds)), 2)
        ml_mae = round(float(mean_absolute_error(y_test, ml_preds)), 2)
        ml_rmse = round(float(root_mean_squared_error(y_test, ml_preds)), 2)

        # Дообучаем финальную модель на всех доступных данных
        rf.fit(X_arr, y_arr)
        self.model = rf
        self.is_trained = True

        self.metrics = {
            "baseline_mae": baseline_mae,
            "baseline_rmse": baseline_rmse,
            "ml_mae": ml_mae,
            "ml_rmse": ml_rmse,
        }
        return self.metrics

    def predict(
        self,
        order_time: Optional[datetime] = None,
        active_orders: Optional[int] = None,
        items_count: int = 1,
    ) -> Optional[int]:
        """
        Возвращает прогноз времени ожидания в минутах.
        Если модель не обучена или произошла ошибка — возвращает None.
        """
        if not self.is_trained or self.model is None:
            return None

        try:
            dt = order_time or datetime.now()
            queue = (
                active_orders
                if active_orders is not None
                else round(self.hourly_queue_averages.get(dt.hour, 2))
            )
            features = np.array([self._extract_features(dt, queue, items_count)])
            pred = float(self.model.predict(features)[0])
            return max(1, round(pred))
        except Exception:
            return None

    def find_freer_slot(
        self,
        current_time: datetime,
        current_wait: int,
        items_count: int = 1,
    ) -> Optional[str]:
        """
        Ищет в ближайшие 2.5 часа (с шагом 30 мин) время, когда ждать меньше минимум на 2 мин.
        """
        if not self.is_trained or self.model is None:
            return None

        best_time = None
        min_wait = current_wait

        for step in range(1, 6):  # +30, +60, +90, +120, +150 минут
            future_dt = current_time + timedelta(minutes=30 * step)
            # Учитываем рабочие часы столовой (09:00 - 18:00)
            if future_dt.hour >= 18 or future_dt.hour < 9:
                break

            expected_queue = round(self.hourly_queue_averages.get(future_dt.hour, 1))
            future_wait = self.predict(future_dt, active_orders=expected_queue, items_count=items_count)

            if future_wait is not None and future_wait <= min_wait - 2:
                min_wait = future_wait
                best_time = future_dt.strftime("%H:%M")

        return best_time

    def format_prediction(
        self,
        order_time: Optional[datetime] = None,
        active_orders: Optional[int] = None,
        items_count: int = 1,
    ) -> str:
        """
        Возвращает строку для бота:
        'сейчас ~14 мин, свободнее в 14:30' или 'очередь неизвестна' (при недоступности модели).
        """
        try:
            dt = order_time or datetime.now()
            minutes = self.predict(dt, active_orders=active_orders, items_count=items_count)
            if minutes is None:
                return "очередь неизвестна"

            freer_time = self.find_freer_slot(dt, minutes, items_count=items_count)
            if freer_time:
                return f"сейчас ~{minutes} мин, свободнее в {freer_time}"
            return f"сейчас ~{minutes} мин"
        except Exception:
            return "очередь неизвестна"


# Глобальный инстанс для использования в боте и веб-сервере
predictor = WaitTimePredictor()


async def get_ai_recommendation(query: str, menu_items: list[dict], cart: list[dict]) -> str:
    return predictor.format_prediction(items_count=max(1, len(cart)))
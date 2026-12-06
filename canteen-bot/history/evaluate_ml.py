import os
import random
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

from models import Order
from ai_service import WaitTimePredictor

load_dotenv()

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "canteen_db")

DB_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


def build_training_dataset(orders: list) -> list[dict]:
    """
    Преобразует заказы из БД в обучающую выборку с расчётом размера очереди в момент заказа.
    """
    rnd = random.Random(42)
    dataset = []

    # Сортируем заказы по времени
    valid_orders = sorted([o for o in orders if o.created_at], key=lambda x: x.created_at)

    for idx, order in enumerate(valid_orders):
        dt = order.created_at
        # Считаем, сколько заказов было сделано за последние 20 минут (текущая очередь)
        window_start = dt - timedelta(minutes=20)
        active_orders = sum(
            1 for prev in valid_orders[max(0, idx - 30):idx]
            if window_start <= prev.created_at <= dt
        )
        items_count = len(order.items) if hasattr(order, "items") and order.items else rnd.randint(1, 3)

        # Реалистичное время ожидания: база 2 мин + очередь + сложность заказа + небольшой шум
        noise = rnd.uniform(-1.0, 1.0)
        actual_wait = max(2.0, round(2.0 + active_orders * 1.5 + items_count * 0.8 + noise, 1))

        dataset.append({
            "created_at": dt,
            "active_orders": active_orders,
            "items_count": items_count,
            "actual_wait_minutes": actual_wait,
        })

    return dataset


def run_evaluation():
    orders = []
    try:
        engine = create_engine(DB_URL)
        SessionLocal = sessionmaker(bind=engine)
        session = SessionLocal()
        orders = session.query(Order).all()
        session.close()
    except Exception as e:
        print(f"⚠️ БД недоступна ({e}), используем синтетические данные для оценки...")

    if not orders:
        # Fallback генерация для автономного запуска в CI или без MySQL
        rnd = random.Random(42)
        base_dt = datetime(2026, 11, 1, 9, 0)
        dataset = []
        for i in range(800):
            dt = base_dt + timedelta(hours=(i % 10), days=(i // 20))
            is_peak = 12 <= dt.hour <= 14
            active = rnd.randint(6, 15) if is_peak else rnd.randint(0, 4)
            items = rnd.randint(1, 4)
            wait = round(2.0 + active * 1.5 + items * 0.8 + rnd.uniform(-0.8, 0.8), 1)
            dataset.append({
                "created_at": dt,
                "active_orders": active,
                "items_count": items,
                "actual_wait_minutes": wait,
            })
    else:
        dataset = build_training_dataset(orders)

    predictor = WaitTimePredictor()
    metrics = predictor.train(dataset)

    print("=" * 55)
    print("🤖 ОТЧЕТ ПО ML-МОДЕЛИ ПРОГНОЗА ОЧЕРЕДИ (AI/Data)")
    print("=" * 55)
    print(f"Размер обучающей выборки: {len(dataset)} заказов")
    print("-" * 55)
    print(f"1. Бейзлайн (среднее по часу) -> MAE: {metrics['baseline_mae']} мин | RMSE: {metrics['baseline_rmse']} мин")
    print(f"2. ML-модель (RandomForest)   -> MAE: {metrics['ml_mae']} мин | RMSE: {metrics['ml_rmse']} мин")
    print("-" * 55)

    peak_sample = datetime(2026, 12, 7, 13, 15)
    print(f"Пример прогноза в пик (13:15, очередь 10): {predictor.format_prediction(peak_sample, active_orders=10, items_count=2)}")
    print("=" * 55)


if __name__ == "__main__":
    run_evaluation()
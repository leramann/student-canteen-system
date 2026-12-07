"""Print a read-only summary of completed orders in the configured MySQL DB."""

from __future__ import annotations

from collections import Counter

from web_server import _db_connect


def load_completed_orders() -> list[dict]:
    with _db_connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """SELECT o.order_id, o.created_at,
                      TIMESTAMPDIFF(MINUTE, o.created_at, h.changed_at) AS wait_minutes,
                      (SELECT COUNT(*) FROM orders earlier
                       WHERE earlier.created_at >= o.created_at - INTERVAL 20 MINUTE
                         AND earlier.created_at < o.created_at) AS active_orders,
                      (SELECT COALESCE(SUM(oi.quantity), 1) FROM order_items oi
                       WHERE oi.order_id = o.order_id) AS items_count
               FROM orders o JOIN order_status_history h ON h.order_id = o.order_id
               WHERE h.status = 'ready' AND h.changed_at IS NOT NULL
                 AND TIMESTAMPDIFF(MINUTE, o.created_at, h.changed_at) >= 0
               ORDER BY o.created_at ASC"""
        )
        rows = cursor.fetchall()
    return [
        {
            "order_id": int(row["order_id"]),
            "created_at": row["created_at"],
            "actual_wait_minutes": float(row["wait_minutes"]),
            "active_orders": int(row["active_orders"] or 0),
            "items_count": int(row["items_count"] or 1),
        }
        for row in rows
    ]


def print_history_report() -> None:
    orders = load_completed_orders()
    if not orders:
        print("История завершённых заказов пуста.")
        return

    dates = [order["created_at"] for order in orders]
    by_hour = Counter(order["created_at"].hour for order in orders)
    print("ОТЧЁТ ПО ИСТОРИИ ЗАКАЗОВ")
    print(f"Период: {min(dates):%Y-%m-%d} — {max(dates):%Y-%m-%d}")
    print(f"Завершённых заказов: {len(orders)}")
    print("Самые загруженные часы:")
    for hour, count in by_hour.most_common(5):
        print(f"  {hour:02d}:00–{hour:02d}:59 — {count}")


if __name__ == "__main__":
    print_history_report()

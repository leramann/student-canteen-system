from decimal import Decimal
from datetime import datetime, timedelta

import pytest
from aiohttp.test_utils import TestClient, TestServer

import web_server


class _RowsCursor:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.rowcount = 1
        self.lastrowid = 61

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    def fetchall(self):
        return self.responses.pop(0) if self.responses else []

    def fetchone(self):
        return self.responses.pop(0) if self.responses else None


class _RowsConnection:
    def __init__(self, responses):
        self.cursor_instance = _RowsCursor(responses)
        self.committed = False
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True
        return False

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.committed = True

    def close(self):
        self.closed = True


def _client(monkeypatch, role, connection=None):
    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda _request, payload=None: {"user_id": 17, "role": role},
    )
    if connection is not None:
        monkeypatch.setattr(web_server, "_db_connect", lambda: connection)
    return TestClient(TestServer(web_server.create_app()))


@pytest.mark.asyncio
async def test_repeat_order_returns_cart_draft_with_current_price(monkeypatch):
    connection = _RowsConnection([[
        {"item_id": 5, "quantity": 2, "name": "Суп", "price": Decimal("135.00"), "is_available": 1}
    ]])
    client = _client(monkeypatch, "student", connection)
    await client.start_server()
    try:
        response = await client.post("/api/my/orders/53/repeat")
        assert response.status == 200
        assert await response.json() == {
            "items": [{"id": 5, "name": "Суп", "price": 135.0, "qty": 2, "is_available": True}]
        }
        assert not connection.committed  # repeat only prepares a cart; it does not create an order
        assert connection.closed
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_repeat_order_rejects_unavailable_item(monkeypatch):
    connection = _RowsConnection([[
        {"item_id": 8, "quantity": 1, "name": "Морс", "price": Decimal("60"), "is_available": 0}
    ]])
    client = _client(monkeypatch, "student", connection)
    await client.start_server()
    try:
        response = await client.post("/api/my/orders/53/repeat")
        assert response.status == 409
        assert "Морс" in await response.text()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_repeat_order_returns_not_found_for_order_without_items(monkeypatch):
    client = _client(monkeypatch, "student", _RowsConnection([[]]))
    await client.start_server()
    try:
        assert (await client.post("/api/my/orders/404/repeat")).status == 404
        assert (await client.post("/api/my/orders/not-a-number/repeat")).status == 400
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_repeat_order_is_student_only(monkeypatch):
    client = _client(monkeypatch, "staff")
    await client.start_server()
    try:
        assert (await client.post("/api/my/orders/53/repeat")).status == 403
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_queue_forecast_returns_model_baseline_and_sample_count(monkeypatch):
    samples = [
        {"hour": 10, "minutes": 10}, {"hour": 10, "minutes": 12},
        {"hour": 11, "minutes": 25}, {"hour": 11, "minutes": 27},
    ]
    client = _client(monkeypatch, "staff", _RowsConnection([samples]))
    await client.start_server()
    try:
        response = await client.get("/api/staff/queue/forecast")
        data = await response.json()
        assert response.status == 200
        assert data["training_samples"] == 4
        assert data["mae_minutes"] is not None
        assert data["baseline_mae_minutes"] is not None
        assert isinstance(data["beats_baseline"], bool)
        assert data["hourly_averages"] == {"10": 11.0, "11": 26.0}
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_queue_forecast_handles_no_training_history(monkeypatch):
    client = _client(monkeypatch, "admin", _RowsConnection([[]]))
    await client.start_server()
    try:
        data = await (await client.get("/api/staff/queue/forecast")).json()
        assert data["training_samples"] == 0
        assert data["mae_minutes"] is None
        assert data["baseline_mae_minutes"] is None
        assert data["beats_baseline"] is False
        assert data["estimated_wait_minutes"] == 5
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_queue_forecast_denies_student(monkeypatch):
    client = _client(monkeypatch, "student")
    await client.start_server()
    try:
        assert (await client.get("/api/staff/queue/forecast")).status == 403
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_queue_forecast_uses_ml_when_real_training_history_is_sufficient(monkeypatch):
    samples = []
    start = datetime(2026, 11, 1, 9, 0)
    for index in range(30):
        created_at = start.replace(hour=9 + index % 9) + timedelta(days=index // 9)
        active_orders = index % 10
        items_count = 1 + index % 3
        samples.append({
            "hour": created_at.hour,
            "created_at": created_at,
            "minutes": 3 + active_orders * 1.2 + items_count * 0.8,
            "active_orders": active_orders,
            "items_count": items_count,
        })
    client = _client(monkeypatch, "staff", _RowsConnection([samples]))
    await client.start_server()
    try:
        response = await client.get("/api/staff/queue/forecast")
        data = await response.json()
        assert response.status == 200
        assert data["training_samples"] == 30
        assert data["model_name"] == "RandomForest"
        assert data["mae_minutes"] is not None
        assert data["ml_rmse_minutes"] is not None
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_admin_menu_create_persists_validated_values(monkeypatch):
    connection = _RowsConnection([])
    client = _client(monkeypatch, "admin", connection)
    await client.start_server()
    try:
        response = await client.post("/api/admin/menu", json={
            "name": "Тестовый морс", "description": "Ягодный", "price": "65",
            "category_id": 2, "avg_prep_time_mins": 4,
        })
        assert response.status == 201
        assert await response.json() == {"item_id": 61}
        assert connection.committed
        assert connection.cursor_instance.calls[0][1] == (2, "Тестовый морс", "Ягодный", Decimal("65.00"), 4, None)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_admin_menu_create_rejects_invalid_payload(monkeypatch):
    client = _client(monkeypatch, "admin")
    await client.start_server()
    try:
        response = await client.post("/api/admin/menu", json={"name": "", "price": -1})
        assert response.status == 400
        assert "Название блюда" in await response.text()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_admin_menu_update_marks_item_unavailable(monkeypatch):
    connection = _RowsConnection([])
    client = _client(monkeypatch, "admin", connection)
    await client.start_server()
    try:
        response = await client.patch("/api/admin/menu/5", json={
            "name": "Суп", "description": "", "price": 150,
            "category_id": 1, "avg_prep_time_mins": 10, "is_available": False,
        })
        assert response.status == 200
        assert await response.json() == {"item_id": 5, "is_available": False}
        assert connection.committed
        assert connection.cursor_instance.calls[0][1][-2:] == (0, 5)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_admin_menu_update_checks_missing_item(monkeypatch):
    connection = _RowsConnection([None])
    connection.cursor_instance.rowcount = 0
    client = _client(monkeypatch, "admin", connection)
    await client.start_server()
    try:
        response = await client.patch("/api/admin/menu/404", json={
            "name": "Суп", "price": 150, "category_id": 1, "avg_prep_time_mins": 10,
        })
        assert response.status == 404
        assert not connection.committed
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_admin_menu_delete_returns_not_found_for_missing_item(monkeypatch):
    connection = _RowsConnection([])
    connection.cursor_instance.rowcount = 0
    client = _client(monkeypatch, "admin", connection)
    await client.start_server()
    try:
        assert (await client.delete("/api/admin/menu/404")).status == 404
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_my_orders_serializes_private_order_and_item_snapshot(monkeypatch):
    connection = _RowsConnection([
        [{
            "order_id": 53, "user_id": 17, "customer_name": "Артём", "status": "new",
            "fulfillment_type": "pickup", "target_time": datetime(2026, 12, 8, 8, 30),
            "total_amount": Decimal("85.00"), "created_at": datetime(2026, 12, 7, 9, 0),
        }],
        [{"order_id": 53, "item_id": 9, "name": "Булочка", "quantity": 1, "unit_price": Decimal("85.00")}],
    ])
    client = _client(monkeypatch, "student", connection)
    await client.start_server()
    try:
        response = await client.get("/api/my/orders")
        assert response.status == 200
        order = (await response.json())["orders"][0]
        assert order["order_id"] == 53
        assert order["target_time"] == "2026-12-08T08:30:00Z"
        assert order["items"] == [{
            "item_id": 9, "name": "Булочка", "quantity": 1,
            "unit_price": 85.0, "line_total": 85.0,
        }]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_my_orders_returns_empty_list_without_second_query(monkeypatch):
    connection = _RowsConnection([[]])
    client = _client(monkeypatch, "student", connection)
    await client.start_server()
    try:
        response = await client.get("/api/my/orders")
        assert response.status == 200
        assert await response.json() == {"orders": []}
        assert len(connection.cursor_instance.calls) == 1
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_staff_queue_and_admin_history_use_distinct_order_scopes(monkeypatch):
    staff_connection = _RowsConnection([[]])
    staff_client = _client(monkeypatch, "staff", staff_connection)
    await staff_client.start_server()
    try:
        response = await staff_client.get("/api/staff/orders")
        assert response.status == 200
        assert await response.json() == {"orders": []}
        sql, params = staff_connection.cursor_instance.calls[0]
        assert "o.status IN" in sql
        assert tuple(params) == tuple(web_server.ACTIVE_ORDER_STATUSES)
    finally:
        await staff_client.close()

    admin_connection = _RowsConnection([[]])
    admin_client = _client(monkeypatch, "admin", admin_connection)
    await admin_client.start_server()
    try:
        response = await admin_client.get("/api/admin/orders")
        assert response.status == 200
        assert await response.json() == {"orders": []}
        sql, params = admin_connection.cursor_instance.calls[0]
        assert "WHERE" not in sql
        assert params == []
    finally:
        await admin_client.close()


@pytest.mark.asyncio
async def test_admin_menu_delete_succeeds_and_commits(monkeypatch):
    connection = _RowsConnection([])
    client = _client(monkeypatch, "admin", connection)
    await client.start_server()
    try:
        response = await client.delete("/api/admin/menu/7")
        assert response.status == 200
        assert await response.json() == {"deleted": True, "item_id": 7}
        assert connection.committed
        assert connection.cursor_instance.calls[0][1] == (7,)
    finally:
        await client.close()

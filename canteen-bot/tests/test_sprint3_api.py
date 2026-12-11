import pytest
from aiohttp.test_utils import TestClient, TestServer
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import web_server


def _future_pickup_date() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()


class _PlaceOrderCursor:
    lastrowid = 88

    def __init__(self):
        self.statements = []
        self.executemany_calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, params=()):
        self.statements.append((statement, params))

    def fetchall(self):
        return [{
            "item_id": 5,
            "name": "Суп",
            "price": Decimal("120.00"),
            "avg_prep_time_mins": 8,
            "is_available": 1,
        }]

    def fetchone(self):
        return {"n": 2}

    def executemany(self, statement, params):
        self.executemany_calls.append((statement, params))


class _PlaceOrderConnection:
    def __init__(self):
        self.cursor_instance = _PlaceOrderCursor()
        self.committed = False
        self.closed = False

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.committed = True

    def rollback(self):
        raise AssertionError("successful order should not roll back")

    def close(self):
        self.closed = True


def test_place_order_persists_pickup_time_and_price_snapshot(monkeypatch):
    connection = _PlaceOrderConnection()
    monkeypatch.setattr(web_server, "_db_connect", lambda: connection)
    pickup_at = datetime(2026, 12, 4, 7, 0)  # UTC-naive for MySQL DATETIME

    result = web_server._place_order(
        17,
        [{"item_id": 5, "quantity": 2}],
        pickup_at=pickup_at,
    )

    order_insert = next(
        call for call in connection.cursor_instance.statements if call[0].startswith("INSERT INTO orders")
    )
    assert "target_time" in order_insert[0]
    assert order_insert[1] == (17, pickup_at, Decimal("240.00"))
    assert connection.cursor_instance.executemany_calls[0][1] == [(88, 5, 2, Decimal("120.00"))]
    assert result["pickup_at"] == "2026-12-04T07:00:00Z"
    assert result["total_amount"] == 240.0
    assert connection.committed
    assert connection.closed


@pytest.mark.asyncio
async def test_create_order_passes_validated_pickup_time_to_backend(monkeypatch):
    monkeypatch.setattr(
        web_server, "_authenticated_user", lambda request, payload=None: {"user_id": 17, "role": "student"}
    )
    captured = {}

    def fake_place_order(user_id, items, *, pickup_at=None):
        captured.update(user_id=user_id, items=items, pickup_at=pickup_at)
        return {"order_id": 12, "pickup_at": "2026-12-04T07:00:00Z"}

    monkeypatch.setattr(web_server, "_place_order", fake_place_order)
    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()
    pickup_date = _future_pickup_date()

    try:
        response = await client.post(
            "/api/orders",
            json={"items": [{"item_id": 5, "quantity": 2}], "pickup_at": f"{pickup_date}T10:00:00+03:00"},
        )

        assert response.status == 201
        assert captured["user_id"] == 17
        assert captured["items"] == [{"item_id": 5, "quantity": 2}]
        assert captured["pickup_at"].tzinfo is None  # normalized to UTC for MySQL DATETIME
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_create_order_rejects_pickup_outside_canteen_hours(monkeypatch):
    monkeypatch.setattr(
        web_server, "_authenticated_user", lambda request, payload=None: {"user_id": 17, "role": "student"}
    )
    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()
    pickup_date = _future_pickup_date()

    try:
        response = await client.post(
            "/api/orders",
            json={"items": [{"item_id": 5}], "pickup_at": f"{pickup_date}T22:00:00+03:00"},
        )

        assert response.status == 400
        assert "Самовывоз доступен" in await response.text()
    finally:
        await client.close()


class _StatusCursor:
    rowcount = 1

    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, params=()):
        self.statements.append((statement, params))

    def fetchone(self):
        return {"status": "cooking", "telegram_id": "123456"}


class _StatusConnection:
    def __init__(self):
        self.cursor_instance = _StatusCursor()
        self.committed = False
        self.closed = False

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.committed = True

    def rollback(self):
        raise AssertionError("successful status update should not roll back")

    def close(self):
        self.closed = True


@pytest.mark.asyncio
async def test_ready_status_sends_customer_notification_after_commit(monkeypatch):
    connection = _StatusConnection()
    notified = []

    monkeypatch.setattr(
        web_server, "_authenticated_user", lambda request, payload=None: {"user_id": 1, "role": "staff"}
    )
    monkeypatch.setattr(web_server, "_db_connect", lambda: connection)

    async def notifier(telegram_id, order_id):
        notified.append((telegram_id, order_id, connection.committed))

    client = TestClient(TestServer(web_server.create_app(ready_notifier=notifier)))
    await client.start_server()

    try:
        response = await client.patch("/api/staff/orders/42/status", json={"status": "ready"})

        assert response.status == 200
        assert await response.json() == {"order_id": 42, "status": "ready"}
        assert notified == [(123456, 42, True)]
        assert connection.closed
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_notification_failure_does_not_undo_ready_status(monkeypatch):
    connection = _StatusConnection()
    monkeypatch.setattr(
        web_server, "_authenticated_user", lambda request, payload=None: {"user_id": 1, "role": "staff"}
    )
    monkeypatch.setattr(web_server, "_db_connect", lambda: connection)

    async def broken_notifier(_telegram_id, _order_id):
        raise RuntimeError("Telegram is temporarily unavailable")

    client = TestClient(TestServer(web_server.create_app(ready_notifier=broken_notifier)))
    await client.start_server()

    try:
        response = await client.patch("/api/staff/orders/42/status", json={"status": "ready"})

        assert response.status == 200
        assert connection.committed
        assert connection.closed
    finally:
        await client.close()

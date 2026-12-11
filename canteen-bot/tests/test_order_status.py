import pytest
from aiohttp.test_utils import TestClient, TestServer

import web_server

class FakeCursor:
    def __init__(self, current_status="new", rowcount=1):
        self.current_status = current_status
        self.rowcount = rowcount
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        if self.current_status is None:
            return None
        return {
            "status": self.current_status,
            "telegram_id": "123456789",
        }

class FakeConnection:
    def __init__(self, current_status="new", rowcount=1):
        self.fake_cursor = FakeCursor(current_status, rowcount)
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True

@pytest.mark.asyncio
async def test_staff_can_update_order_status(monkeypatch):
    user = {"user_id": 7, "role": "staff"}
    connection = FakeConnection(current_status="new")

    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: user,
    )
    monkeypatch.setattr(
        web_server,
        "_db_connect",
        lambda: connection,
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/1/status",
            json={"status": "accepted"},
        )

        assert response.status == 200
        assert await response.json() == {
            "order_id": 1,
            "status": "accepted",
        }
        assert connection.committed is True
        assert connection.rolled_back is False
        assert connection.closed is True

    finally:
        await client.close()

@pytest.mark.asyncio
async def test_order_status_update_rejects_invalid_transition(monkeypatch):
    connection = FakeConnection(current_status="new")

    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 7,
            "role": "staff",
        },
    )
    monkeypatch.setattr(
        web_server,
        "_db_connect",
        lambda: connection,
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/1/status",
            json={"status": "ready"},
        )

        assert response.status == 409
        assert connection.rolled_back is True
        assert connection.closed is True

    finally:
        await client.close()

@pytest.mark.asyncio
async def test_order_status_update_returns_404_when_order_missing(monkeypatch):
    connection = FakeConnection(current_status=None)

    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 7,
            "role": "staff",
        },
    )
    monkeypatch.setattr(
        web_server,
        "_db_connect",
        lambda: connection,
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/999/status",
            json={"status": "accepted"},
        )

        assert response.status == 404
        assert connection.rolled_back is True

    finally:
        await client.close()

@pytest.mark.asyncio
async def test_order_status_update_returns_400_for_invalid_status(monkeypatch):
    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 7,
            "role": "staff",
        },
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/1/status",
            json={"status": 123},
        )

        assert response.status == 400

    finally:
        await client.close()

@pytest.mark.asyncio
async def test_order_status_update_returns_400_for_invalid_order_id(monkeypatch):
    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 7,
            "role": "staff",
        },
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/abc/status",
            json={"status": "accepted"},
        )

        assert response.status == 400

    finally:
        await client.close()

@pytest.mark.asyncio
async def test_order_status_update_returns_409_when_another_staff_changed_it(
    monkeypatch,
):
    connection = FakeConnection(
        current_status="new",
        rowcount=0,
    )

    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 7,
            "role": "admin",
        },
    )
    monkeypatch.setattr(
        web_server,
        "_db_connect",
        lambda: connection,
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.patch(
            "/api/staff/orders/1/status",
            json={"status": "accepted"},
        )

        assert response.status == 409
        assert connection.rolled_back is True
        assert connection.closed is True

    finally:
        await client.close()
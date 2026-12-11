import pytest
from aiohttp.test_utils import TestClient, TestServer

import web_server

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "path", "expected_kwargs"),
    [
        ("student", "/api/my/orders", {}),
        ("staff", "/api/my/orders", {}),
        ("admin", "/api/my/orders", {}),
        ("staff", "/api/staff/orders", {"active_only": True}),
        ("admin", "/api/staff/orders", {"active_only": True}),
        ("admin", "/api/admin/orders", {"all_orders": True}),
    ],
)
async def test_user_can_access_allowed_routes(
    monkeypatch, role, path, expected_kwargs
):
    user = {
        "user_id": 7,
        "role": role,
    }

    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: user,
    )

    calls = []

    def fake_orders_for_user(user_id, **kwargs):
        calls.append((user_id, kwargs))
        return [
            {
                "order_id": 1,
                "status": "new",
                "total": 150.0,
            }
        ]

    monkeypatch.setattr(
        web_server,
        "_orders_for_user",
        fake_orders_for_user,
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.get(path)

        assert response.status == 200

        data = await response.json()

        assert len(data["orders"]) == 1
        assert data["orders"][0]["order_id"] == 1

        assert calls == [(7, expected_kwargs)]

    finally:
        await client.close()
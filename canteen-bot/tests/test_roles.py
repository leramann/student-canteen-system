import pytest
from aiohttp.test_utils import TestClient, TestServer

import web_server

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "method", "path"),
    [
        # Студент не должен иметь доступ к функциям staff и admin
        ("student", "GET", "/api/staff/orders"),
        ("student", "GET", "/api/staff/queue/forecast"),
        ("student", "PATCH", "/api/staff/orders/1/status"),
        ("student", "GET", "/api/admin/orders"),
        ("student", "GET", "/api/admin/menu"),
        ("student", "POST", "/api/admin/menu"),
        ("student", "PATCH", "/api/admin/menu/1"),
        ("student", "DELETE", "/api/admin/menu/1"),

        # Staff не должен иметь доступ к функциям только для student
        ("staff", "POST", "/api/orders"),
        ("staff", "POST", "/api/my/orders/1/repeat"),

        # Staff не должен иметь доступ к функциям admin
        ("staff", "GET", "/api/admin/orders"),
        ("staff", "GET", "/api/admin/menu"),
        ("staff", "POST", "/api/admin/menu"),
        ("staff", "PATCH", "/api/admin/menu/1"),
        ("staff", "DELETE", "/api/admin/menu/1"),

        # Admin не должен выполнять действия, доступные только student
        ("admin", "POST", "/api/orders"),
        ("admin", "POST", "/api/my/orders/1/repeat"),
    ],
)
async def test_user_cannot_access_forbidden_routes(
    monkeypatch, role, method, path
):
    # Подменяем авторизацию: используем тестового пользователя
    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda request, payload=None: {
            "user_id": 1,
            "role": role,
        },
    )

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()

    try:
        response = await client.request(method, path, json={})
        assert response.status == 403

    finally:
        await client.close()
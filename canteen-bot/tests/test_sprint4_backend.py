import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from aiohttp import web

import web_server


TEST_BOT_TOKEN = "unit-test-token-only"


def _signed_init_data(*, telegram_id=12345, auth_date=None, extra_fields=None):
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "user": json.dumps({"id": telegram_id, "first_name": "Тест"}, separators=(",", ":")),
    }
    fields.update(extra_fields or {})
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TEST_BOT_TOKEN.encode(), hashlib.sha256).digest()
    signature = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": signature})


def test_telegram_init_data_accepts_valid_signature_and_returns_integer_id(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)

    user = web_server.verify_telegram_init_data(_signed_init_data(telegram_id="12345"))

    assert user["id"] == 12345
    assert user["first_name"] == "Тест"


@pytest.mark.parametrize("init_data", ["", "bad-format", "auth_date=1"])
def test_telegram_init_data_rejects_empty_malformed_or_unsigned_payload(monkeypatch, init_data):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(init_data)


def test_telegram_init_data_requires_configured_token(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(web.HTTPServiceUnavailable):
        web_server.verify_telegram_init_data("auth_date=1")


def test_telegram_init_data_rejects_tampered_payload(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)
    signed = _signed_init_data(telegram_id=12345)
    tampered = signed.replace("12345", "54321")

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(tampered)


@pytest.mark.parametrize("auth_date", [lambda: int(time.time()) - 86_401, lambda: int(time.time()) + 61])
def test_telegram_init_data_rejects_expired_or_future_signature(monkeypatch, auth_date):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(_signed_init_data(auth_date=auth_date()))


def test_telegram_init_data_rejects_nonpositive_user_id(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(_signed_init_data(telegram_id=0))


class _ProfileCursor:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def execute(self, query, params=()):
        self.calls.append((query, params))

    def fetchone(self):
        return self.responses.pop(0)


def test_database_role_wins_over_role_supplied_by_browser(monkeypatch):
    monkeypatch.delenv("STAFF_TELEGRAM_IDS", raising=False)
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    cursor = _ProfileCursor([{"user_id": 4, "full_name": "Студент", "role": "student"}])

    profile = web_server._get_app_user(cursor, {"id": 12345, "role": "admin"})

    assert profile["role"] == "student"
    assert len(cursor.calls) == 1  # no role update from untrusted client data


def test_allowlisted_existing_profile_gets_server_configured_role(monkeypatch):
    monkeypatch.setenv("STAFF_TELEGRAM_IDS", "12345")
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    cursor = _ProfileCursor([{"user_id": 4, "full_name": "Тест", "role": "student"}])

    profile = web_server._get_app_user(cursor, {"id": 12345})

    assert profile["role"] == "staff"
    assert cursor.calls[1][0].startswith("UPDATE users SET role")
    assert cursor.calls[1][1] == ("staff", 4)


def test_new_profile_defaults_to_student_and_ignores_requested_role(monkeypatch):
    monkeypatch.delenv("STAFF_TELEGRAM_IDS", raising=False)
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    cursor = _ProfileCursor([
        None,
        {"user_id": 8, "full_name": "Тестовый Пользователь", "role": "student"},
    ])

    profile = web_server._get_app_user(cursor, {
        "id": 98765, "first_name": "Тестовый", "last_name": "Пользователь", "role": "admin",
    })

    assert profile["role"] == "student"
    assert cursor.calls[1][1] == ("Тестовый Пользователь", "98765", "student")


@pytest.mark.asyncio
async def test_admin_route_rejects_student_before_database_access(monkeypatch):
    monkeypatch.setattr(
        web_server,
        "_authenticated_user",
        lambda _request, payload=None: {"user_id": 9, "role": "student"},
    )
    monkeypatch.setattr(web_server, "_db_connect", lambda: pytest.fail("database must not be queried"))

    from aiohttp.test_utils import TestClient, TestServer

    client = TestClient(TestServer(web_server.create_app()))
    await client.start_server()
    try:
        response = await client.get("/api/admin/orders")
        assert response.status == 403
    finally:
        await client.close()

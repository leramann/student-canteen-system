import hashlib
import hmac
import json
import time
from decimal import Decimal
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from aiohttp import web

import web_server

def make_init_data(token, user, auth_date=None):
    if auth_date is None:
        auth_date = int(time.time())

    fields = {
        "auth_date": str(auth_date),
        "user": json.dumps(user),
    }

    data = "\n".join(
        f"{key}={value}" for key, value in sorted(fields.items())
    )

    secret = hmac.new(
        b"WebAppData", token.encode(), hashlib.sha256
    ).digest()

    signature = hmac.new(
        secret, data.encode(), hashlib.sha256
    ).hexdigest()

    fields["hash"] = signature
    return urlencode(fields)

def test_decimal_json_converts_decimal():
    assert web_server._decimal_json(Decimal("12.50")) == 12.5

def test_decimal_json_keeps_other_values():
    assert web_server._decimal_json("text") == "text"
    assert web_server._decimal_json(10) == 10

def test_init_data_from_request_header():
    request = SimpleNamespace(
        headers={"X-Telegram-Init-Data": "header-data"}
    )
    assert web_server._init_data_from_request(request) == "header-data"

def test_init_data_from_request_payload():
    request = SimpleNamespace(headers={})
    assert web_server._init_data_from_request(
        request, {"init_data": "payload-data"}
    ) == "payload-data"

def test_init_data_from_request_without_data():
    request = SimpleNamespace(headers={})
    assert web_server._init_data_from_request(request) == ""

def test_require_role_allows_permitted_role():
    web_server._require_role({"role": "staff"}, "staff", "admin")

def test_require_role_rejects_forbidden_role():
    with pytest.raises(web.HTTPForbidden):
        web_server._require_role({"role": "student"}, "staff", "admin")

def test_verify_telegram_init_data_success(monkeypatch):
    token = "test-token"
    monkeypatch.setenv("BOT_TOKEN", token)
    init_data = make_init_data(token, {"id": 12345, "first_name": "Test"})

    result = web_server.verify_telegram_init_data(init_data)

    assert result["id"] == 12345
    assert result["first_name"] == "Test"

def test_verify_telegram_init_data_without_token(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    with pytest.raises(web.HTTPServiceUnavailable):
        web_server.verify_telegram_init_data("some-data")

def test_verify_telegram_init_data_empty(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data("")

def test_verify_telegram_init_data_too_long(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data("a" * 16385)

def test_verify_telegram_init_data_malformed(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data("invalid data")

def test_verify_telegram_init_data_duplicate_fields(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data("auth_date=1&auth_date=2")

def test_verify_telegram_init_data_invalid_signature(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    data = "auth_date=123&user=%7B%22id%22%3A1%7D&hash=" + "0" * 64

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(data)

@pytest.mark.parametrize(
    "auth_date",
    [
        lambda: int(time.time()) + 120,
        lambda: int(time.time()) - 86401,
    ],
)
def test_verify_telegram_init_data_invalid_date(monkeypatch, auth_date):
    token = "test-token"
    monkeypatch.setenv("BOT_TOKEN", token)
    init_data = make_init_data(token, {"id": 12345}, auth_date())

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(init_data)

def test_verify_telegram_init_data_invalid_user_id(monkeypatch):
    token ="test-token"
    monkeypatch.setenv("BOT_TOKEN", token)
    init_data = make_init_data(token, {"id": 0})

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(init_data)

def test_verify_telegram_init_data_missing_user(monkeypatch):
    token = "test-token"
    monkeypatch.setenv("BOT_TOKEN", token)
    init_data = make_init_data(token, {})

    with pytest.raises(web.HTTPUnauthorized):
        web_server.verify_telegram_init_data(init_data)
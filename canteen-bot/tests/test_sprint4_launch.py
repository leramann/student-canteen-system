import asyncio
import importlib
import sys
from types import SimpleNamespace

import pytest

import run_local_tunnel


TEST_BOT_TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqr"


@pytest.fixture
def bot_module(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", TEST_BOT_TOKEN)
    monkeypatch.setenv("WEBAPP_URL", "https://demo.example")
    sys.modules.pop("main", None)
    module = importlib.import_module("main")
    yield module
    sys.modules.pop("main", None)


@pytest.mark.asyncio
async def test_start_handler_removes_old_keyboard_and_offers_web_app(bot_module):
    class Message:
        from_user = SimpleNamespace(first_name="Демо")

        def __init__(self):
            self.answers = []

        async def answer(self, text, *, reply_markup):
            self.answers.append((text, reply_markup))

    message = Message()

    await bot_module.command_start_handler(message)

    assert len(message.answers) == 2
    assert isinstance(message.answers[0][1], bot_module.ReplyKeyboardRemove)
    markup = message.answers[1][1]
    assert isinstance(markup, bot_module.InlineKeyboardMarkup)
    assert markup.inline_keyboard[0][0].web_app.url == "https://demo.example"
    assert "Демо" in message.answers[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("web_server_started", [False, True])
async def test_main_starts_or_reuses_web_server_and_closes_bot(bot_module, monkeypatch, web_server_started):
    events = []

    async def start_polling(_bot):
        events.append("polling")

    async def close_session():
        events.append("bot-closed")

    monkeypatch.setattr(bot_module.dp, "start_polling", start_polling)
    monkeypatch.setattr(bot_module.bot.session, "close", close_session)

    if not web_server_started:
        from aiohttp import web

        class Runner:
            def __init__(self, app):
                events.append(("runner", app))

            async def setup(self):
                events.append("runner-setup")

            async def cleanup(self):
                events.append("runner-cleanup")

        class Site:
            def __init__(self, _runner, host, port):
                events.append(("site", host, port))

            async def start(self):
                events.append("site-start")

        monkeypatch.setattr(bot_module, "create_app", lambda **_kwargs: "test-app")
        monkeypatch.setattr(web, "AppRunner", Runner)
        monkeypatch.setattr(web, "TCPSite", Site)

    await bot_module.main(web_server_started=web_server_started)

    assert "polling" in events
    assert "bot-closed" in events
    assert ("runner-setup" in events) is (not web_server_started)
    assert ("runner-cleanup" in events) is (not web_server_started)


@pytest.mark.asyncio
async def test_bot_ready_notification_targets_expected_chat(bot_module, monkeypatch):
    sent = []

    async def send_message(**kwargs):
        sent.append(kwargs)

    monkeypatch.setattr(bot_module.bot, "send_message", send_message)

    await bot_module.notify_order_ready(9876, 42)

    assert sent == [{"chat_id": 9876, "text": "✅ Ваш заказ №42 готов к выдаче!"}]


def test_find_ssh_returns_path_or_reports_missing_client(monkeypatch):
    monkeypatch.setattr(run_local_tunnel.shutil, "which", lambda name: "C:/Windows/ssh.exe")
    assert run_local_tunnel.find_ssh() == "C:/Windows/ssh.exe"

    monkeypatch.setattr(run_local_tunnel.shutil, "which", lambda _name: None)
    with pytest.raises(RuntimeError, match="ssh.exe"):
        run_local_tunnel.find_ssh()


class _FakeReader:
    def __init__(self, lines):
        self.lines = list(lines)

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""

    def __aiter__(self):
        self._async_lines = iter(self.lines)
        return self

    async def __anext__(self):
        try:
            return next(self._async_lines)
        except StopIteration:
            raise StopAsyncIteration


class _FakeProcess:
    def __init__(self, lines, returncode=0):
        self.stdout = _FakeReader(lines)
        self.returncode = returncode

    async def wait(self):
        return self.returncode


@pytest.mark.asyncio
async def test_wait_for_tunnel_returns_detected_url(capsys):
    process = _FakeProcess([
        b"SSH connection established\n",
        b"Forwarding HTTPS://A1B2.serveousercontent.com\n",
    ])

    url = await run_local_tunnel.wait_for_tunnel(process)

    assert url == "HTTPS://A1B2.serveousercontent.com"
    assert "SSH connection established" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_wait_for_tunnel_reports_process_exit_before_url():
    with pytest.raises(RuntimeError, match="код 255"):
        await run_local_tunnel.wait_for_tunnel(_FakeProcess([], returncode=255))


@pytest.mark.asyncio
async def test_print_tunnel_output_streams_process_lines(capsys):
    await run_local_tunnel.print_tunnel_output(_FakeProcess([b"forwarding ready\n"]))

    assert "forwarding ready" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_local_tunnel_run_lifecycle_uses_fakes_and_closes_server(monkeypatch):
    events = []

    class Runner:
        def __init__(self, app):
            events.append(("runner", app))

        async def setup(self):
            events.append("setup")

        async def cleanup(self):
            events.append("cleanup")

    class Site:
        def __init__(self, _runner, host, port):
            events.append(("site", host, port))

        async def start(self):
            events.append("site-start")

    class Bot:
        async def set_chat_menu_button(self, *, menu_button):
            events.append(("menu-button", menu_button.web_app.url))

    class Process:
        stdout = object()
        returncode = 0

    async def create_process(*args, **kwargs):
        events.append(("ssh-command", args, kwargs))
        return Process()

    async def consume_output(_process):
        await asyncio.Event().wait()

    async def wait_url(_process):
        return "https://fresh.serveousercontent.com"

    async def bot_main(*, web_server_started):
        events.append(("bot-main", web_server_started))

    from aiohttp import web

    monkeypatch.setattr(run_local_tunnel, "create_app", lambda **_kwargs: "test-app")
    monkeypatch.setattr(web, "AppRunner", Runner)
    monkeypatch.setattr(web, "TCPSite", Site)
    monkeypatch.setattr(run_local_tunnel, "find_ssh", lambda: "ssh-test")
    monkeypatch.setattr(run_local_tunnel.asyncio, "create_subprocess_exec", create_process)
    monkeypatch.setattr(run_local_tunnel, "wait_for_tunnel", wait_url)
    monkeypatch.setattr(run_local_tunnel, "print_tunnel_output", consume_output)
    monkeypatch.setitem(sys.modules, "main", SimpleNamespace(bot=Bot(), main=bot_main))

    await run_local_tunnel.run()

    assert "setup" in events and "site-start" in events and "cleanup" in events
    assert ("menu-button", "https://fresh.serveousercontent.com") in events
    assert ("bot-main", True) in events

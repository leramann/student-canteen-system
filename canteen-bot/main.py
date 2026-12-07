import asyncio
import logging
import os
import sys
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
    WebAppInfo,
)
from web_server import create_app

TOKEN = os.getenv("BOT_TOKEN", "")
if not TOKEN:
    raise RuntimeError(
        "BOT_TOKEN is missing; set it in the local .env or hosting variables"
    )

WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com")
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.getenv("WEB_PORT", os.getenv("PORT", "8084")))

bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


@dp.message(CommandStart())
async def command_start_handler(message: Message) -> None:
    user_name = message.from_user.first_name if message.from_user else "друг"
    web_app_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🍽 Перейти в веб-апп",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            ]
        ]
    )

    # Remove the old chat-order reply keyboard for users who saw the previous flow.
    await message.answer(
        f"Привет, {user_name}! 👋\n"
        "Меню, корзина и оформление заказа доступны только в веб-приложении.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await message.answer("Нажмите кнопку, чтобы открыть веб-приложение:", reply_markup=web_app_kb)


async def main(web_server_started: bool = False) -> None:
    from aiohttp import web

    runner = None
    if not web_server_started:
        app = create_app(ready_notifier=notify_order_ready)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, WEB_HOST, WEB_PORT)
        await site.start()
        print(f"Сайт успешно запущен: http://localhost:{WEB_PORT}")

    print("Бот запущен и ожидает сообщения...")

    try:
        await dp.start_polling(bot)
    finally:
        try:
            if runner is not None:
                await runner.cleanup()
        finally:
            await bot.session.close()


async def notify_order_ready(telegram_id: int, order_id: int) -> None:
    await bot.send_message(
        chat_id=telegram_id,
        text=f"✅ Ваш заказ №{order_id} готов к выдаче!",
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен.")

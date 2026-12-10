import asyncio
import logging
import sys
import os
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, html
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from aiogram import F

from web_server import create_app

TOKEN = os.getenv("BOT_TOKEN", "")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing; set it in the local .env or hosting variables")
WEBAPP_URL = os.environ["WEBAPP_URL"]
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0")
WEB_PORT = int(os.getenv("WEB_PORT", os.getenv("PORT", "80")))

bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


@dp.message(CommandStart())
async def command_start_handler(message: Message) -> None:
    user_name = message.from_user.first_name
    
    # Кнопка для WebApp
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🍽 Открыть WebApp", web_app=WebAppInfo(url=WEBAPP_URL))
    ]])
    
    # Кнопка для заказа в чате (FSM)
    fsm_kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="🛒 Сделать заказ в чате")]], 
        resize_keyboard=True
    )

    await message.answer(
        f"Привет, {user_name}! 👋\n"
        f"Добро пожаловать в столовую.\n"
        f"Жми кнопку ниже, чтобы заказать еду прямо в чате.",
        reply_markup=fsm_kb
    )
    await message.answer("Или открой меню на сайте:", reply_markup=kb)

# --- СОСТОЯНИЯ ДЛЯ ЗАКАЗА (FSM) ---
class OrderStates(StatesGroup):
    choosing_category = State()
    choosing_dish = State()
    choosing_quantity = State()
    confirming = State()

# Тестовые блюда (пока нет API)
TEST_MENU = {
    "Первые блюда": [
        {"id": 1, "name": "Борщ", "price": 150},
        {"id": 2, "name": "Суп-лапша", "price": 120}
    ],
    "Вторые блюда": [
        {"id": 3, "name": "Плов", "price": 180},
        {"id": 4, "name": "Котлета по-киевски", "price": 220}
    ]
}

# Кнопка отмены
cancel_kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="/cancel")]], resize_keyboard=True)

@dp.message(F.text == "🛒 Сделать заказ в чате")
async def start_order(message: Message, state: FSMContext):
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=cat)] for cat in TEST_MENU.keys()] + [[KeyboardButton(text="/cancel")]],
        resize_keyboard=True
    )
    await message.answer("Выберите категорию:", reply_markup=kb)
    await state.set_state(OrderStates.choosing_category)

@dp.message(OrderStates.choosing_category)
async def process_category(message: Message, state: FSMContext):
    if message.text not in TEST_MENU:
        await message.answer("Выберите категорию из списка.")
        return
    
    await state.update_data(category=message.text)
    dishes = TEST_MENU[message.text]
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=f"{d['name']} - {d['price']}₽")] for d in dishes] + [[KeyboardButton(text="/cancel")]],
        resize_keyboard=True
    )
    await message.answer(f"Блюда в категории {message.text}:", reply_markup=kb)
    await state.set_state(OrderStates.choosing_dish)

@dp.message(OrderStates.choosing_dish)
async def process_dish(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await cancel_order(message, state)
        return
    
    dish_name = message.text.split(" - ")[0]
    data = await state.get_data()
    category = data.get("category")
    
    dish = next((d for d in TEST_MENU[category] if d["name"] == dish_name), None)
    if not dish:
        await message.answer("Выберите блюдо из списка.")
        return
        
    await state.update_data(dish=dish)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=str(i))] for i in range(1, 6)] + [[KeyboardButton(text="/cancel")]],
        resize_keyboard=True
    )
    await message.answer(f"Сколько порций {dish['name']} заказать?", reply_markup=kb)
    await state.set_state(OrderStates.choosing_quantity)

@dp.message(OrderStates.choosing_quantity)
async def process_quantity(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await cancel_order(message, state)
        return
        
    if not message.text.isdigit() or int(message.text) <= 0:
        await message.answer("Введите число больше нуля.")
        return
        
    data = await state.get_data()
    dish = data.get("dish")
    qty = int(message.text)
    total = dish["price"] * qty
    
    await state.update_data(qty=qty, total=total)
    
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="✅ Подтвердить")], [KeyboardButton(text="/cancel")]],
        resize_keyboard=True
    )
    await message.answer(
        f"Вы заказали: {dish['name']} x{qty}\nИтого: {total}₽\nПодтверждаем?",
        reply_markup=kb
    )
    await state.set_state(OrderStates.confirming)

@dp.message(OrderStates.confirming)
async def process_confirm(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await cancel_order(message, state)
        return
        
    if message.text == "✅ Подтвердить":
        await message.answer("✅ Заказ принят! Ваш номер в очереди: #42\nОжидайте готовности.", reply_markup=ReplyKeyboardRemove())
        await state.clear()
    else:
        await message.answer("Нажмите 'Подтвердить' или /cancel.")

@dp.message(Command("cancel"))
async def cancel_order(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Заказ отменен. Жмите 'Сделать заказ', чтобы начать заново.", reply_markup=ReplyKeyboardRemove())


async def main() -> None:
    from aiohttp import web

    app = create_app()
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
            await runner.cleanup()
        finally:
            await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен.")

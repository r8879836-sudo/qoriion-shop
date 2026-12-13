
import os
import sqlite3
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation

import telebot
from telebot import types
from flask import Flask, request

# =============== НАСТРОЙКИ ===============

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
MONO_CARD = os.getenv("MONO_CARD", "")
TON_WALLET = os.getenv("TON_WALLET", "")
TON_BUY_RATE = Decimal(os.getenv("TON_BUY_RATE", "38"))
TON_SELL_RATE = Decimal(os.getenv("TON_SELL_RATE", "38"))

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")
if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL is missing")

logging.basicConfig(level=logging.INFO)
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# =============== БАЗА ДАННЫХ ===============

def db():
    conn = sqlite3.connect("shop.db")
    conn.row_factory = sqlite3.Row
    return conn

with db() as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            created TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount TEXT,
            price TEXT,
            status TEXT,
            created TEXT,
            details TEXT
        )
    """)

def save_user(user):
    with db() as conn:
        conn.execute("""
            INSERT INTO users(id, username, first_name, created)
            VALUES(?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
            username=excluded.username,
            first_name=excluded.first_name
        """, (
            user.id, user.username or "",
            user.first_name or "",
            datetime.now().isoformat()
        ))

def create_order(user, product, amount, price, details=""):
    with db() as conn:
        cur = conn.execute("""
            INSERT INTO orders
            (user_id, username, product, amount, price, status, created, details)
            VALUES(?,?,?,?,?,?,?,?)
        """, (
            user.id, user.username or "",
            product, str(amount), str(price),
            "На проверке", datetime.now().isoformat(), details
        ))
        return cur.lastrowid

def get_orders(user_id):
    with db() as conn:
        return conn.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
            (user_id,)
        ).fetchall()

# =============== МЕНЮ ===============

def main_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=3)
    m.add(
        "⭐ Купить Stars", "💎 Premium", "💰 Купить TON",
        "📤 Продать Stars", "📥 Продать TON", "👤 Профиль",
        "📦 Мои заказы", "⭐ Отзывы", "🆘 Поддержка"
    )
    return m

def cancel_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.add("❌ Отмена")
    return m

states = {}

def ask(chat_id, text, state):
    states[chat_id] = state
    bot.send_message(chat_id, text, reply_markup=cancel_menu())

def start(message):
    save_user(message.from_user)
    bot.send_message(
        message.chat.id,
        "✨ <b>QORIIОN SHOP</b>\n"
        "━━━━━━━━━━━━━━\n"
        "Добро пожаловать в магазин!\n"
        "Покупка и продажа цифровых товаров.\n\n"
        "Выбери нужный раздел ниже 👇",
        parse_mode="HTML",
        reply_markup=main_menu()
    )

@bot.message_handler(commands=["start"])
def start_handler(message):
    states.pop(message.chat.id, None)
    start(message)

@bot.message_handler(commands=["admin"])
def admin_handler(message):
    if message.from_user.id != ADMIN_ID:
        return
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton("📋 Заказы", callback_data="admin_orders"))
    bot.send_message(message.chat.id, "⚙️ Панель администратора", reply_markup=m)

# =============== КАТАЛОГИ ===============

STARS = {
    50: 38,
    100: 77,
    150: 113,
    200: 150,
    500: 300,
    1000: 750,
    5000: 3570
}

PREMIUM = {
    "3 месяца": 659,
    "6 месяцев": 1100,
    "12 месяцев": 1800
}

def catalog(chat_id, title, items, prefix):
    m = types.InlineKeyboardMarkup(row_width=2)
    for name, price in items:
        m.add(types.InlineKeyboardButton(
            f"{name} — {price} ₴",
            callback_data=f"{prefix}:{name}"
        ))
    bot.send_message(chat_id, title, reply_markup=m)

@bot.message_handler(func=lambda m: m.text == "⭐ Купить Stars")
def stars_menu(message):
    catalog(
        message.chat.id,
        "⭐ <b>КАТАЛОГ TELEGRAM STARS</b>",
        [(str(k) + " Stars", v) for k, v in STARS.items()],
        "stars"
    )
    bot.send_message(message.chat.id, "Или введи своё количество Stars (от 50):")

@bot.message_handler(func=lambda m: m.text == "💎 Premium")
def premium_menu(message):
    catalog(
        message.chat.id,
        "💎 <b>TELEGRAM PREMIUM</b>",
        list(PREMIUM.items()),
        "premium"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("stars:"))
def stars_callback(call):
    name = call.data.split(":", 1)[1]
    amount = int(name.split()[0])
    price = STARS[amount]
    bot.answer_callback_query(call.id)
    ask(
        call.message.chat.id,
        f"⭐ Заказ: {amount} Stars\nЦена: {price} ₴\n\n"
        "Отправь @username получателя:",
        {"type": "username", "product": f"{amount} Telegram Stars",
         "amount": amount, "price": price}
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("premium:"))
def premium_callback(call):
    period = call.data.split(":", 1)[1]
    price = PREMIUM[period]
    bot.answer_callback_query(call.id)
    ask(
        call.message.chat.id,
        f"💎 Premium на {period}\nЦена: {price} ₴\n\n"
        "Отправь @username получателя:",
        {"type": "username", "product": f"Telegram Premium {period}",
         "amount": period.split()[0], "price": price}
    )

# =============== ПОКУПКА И ПРОДАЖА TON ===============

@bot.message_handler(func=lambda m: m.text == "💰 Купить TON")
def buy_ton(message):
    ask(message.chat.id, f"💰 Курс покупки: {TON_BUY_RATE} ₴ за 1 TON.\n\nВведи количество TON:", {"type": "ton_buy"})

@bot.message_handler(func=lambda m: m.text == "📥 Продать TON")
def sell_ton(message):
    ask(message.chat.id, f"📥 Курс продажи: {TON_SELL_RATE} ₴ за 1 TON.\n\nВведи количество TON:", {"type": "ton_sell"})

@bot.message_handler(func=lambda m: m.text == "📤 Продать Stars")
def sell_stars(message):
    ask(message.chat.id, "⭐ Введи количество Stars, которое хочешь продать (от 50):", {"type": "stars_sell"})

# =============== ОПЛАТА И ЗАКАЗЫ ===============

def payment_menu(chat_id, state):
    states[chat_id] = {"type": "payment", **state}
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.add("💳 Monobank", "💎 TON")
    m.add("❌ Отмена")
    bot.send_message(chat_id, "Выбери способ оплаты:", reply_markup=m)

def payout_menu(chat_id, state):
    states[chat_id] = {"type": "payout", **state}
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.add("💳 Monobank", "💎 TON")
    m.add("❌ Отмена")
    bot.send_message(chat_id, "Выбери способ получения выплаты:", reply_markup=m)

def finish_order(message, state, details):
    order_id = create_order(
        message.from_user,
        state["product"],
        state["amount"],
        state["price"],
        details
    )
    bot.send_message(
        message.chat.id,
        f"✅ <b>Заказ #{order_id} создан!</b>\n"
        f"Товар: {state['product']}\n"
        f"Количество: {state['amount']}\n"
        f"Сумма: {state['price']} ₴\n"
        "Статус: На проверке.\n\n"
        "Администратор проверит заказ вручную.",
        parse_mode="HTML",
        reply_markup=main_menu()
    )
    bot.send_message(
        ADMIN_ID,
        f"🆕 <b>НОВЫЙ ЗАКАЗ #{order_id}</b>\n"
        f"Пользователь: {message.from_user.id}\n"
        f"Товар: {state['product']}\n"
        f"Количество: {state['amount']}\n"
        f"Сумма: {state['price']} ₴\n"
        f"Данные: {details}",
        parse_mode="HTML"
    )
    states.pop(message.chat.id, None)

@bot.message_handler(func=lambda m: True, content_types=["text", "photo"])
def all_messages(message):
    chat_id = message.chat.id
    user = message.from_user
    save_user(user)
    text = (message.text or "").strip()

    if text == "❌ Отмена":
        states.pop(chat_id, None)
        bot.send_message(chat_id, "Действие отменено.", reply_markup=main_menu())
        return

    if text == "👤 Профиль":
        orders = get_orders(user.id)
        count = len(orders)
        level = "Новичок" if count == 0 else "Клиент" if count < 3 else "VIP"
        bot.send_message(
            chat_id,
            f"👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
            f"ID: <code>{user.id}</code>\n"
            f"Имя: {user.first_name}\n"
            f"Уровень: {level}\n"
            f"Заказов: {count}",
            parse_mode="HTML",
            reply_markup=main_menu()
        )
        return

    if text == "📦 Мои заказы":
        orders = get_orders(user.id)
        if not orders:
            bot.send_message(chat_id, "Заказов пока нет.", reply_markup=main_menu())
            return
        result = "📦 <b>ТВОИ ЗАКАЗЫ</b>\n\n"
        for o in orders:
            result += f"#{o['id']} — {o['product']}\n{o['price']} ₴ · {o['status']}\n\n"
        bot.send_message(chat_id, result, parse_mode="HTML", reply_markup=main_menu())
        return

    if text == "⭐ Отзывы":
        bot.send_message(chat_id, f"⭐ Наш канал отзывов: {CHANNEL}", reply_markup=main_menu())
        return

    if text == "🆘 Поддержка":
        bot.send_message(chat_id, f"🆘 Поддержка: {SUPPORT}", reply_markup=main_menu())
        return

    state = states.get(chat_id)
    if not state:
        if text.isdigit() and int(text) >= 50:
            amount = int(text)
            price = round(amount * 0.77)
            ask(chat_id, f"⭐ {amount} Stars — {price} ₴\n\nОтправь @username получателя:", {
                "type": "username", "product": f"{amount} Telegram Stars",
                "amount": amount, "price": price
            })
            return
        bot.send_message(chat_id, "Выбери раздел в меню 👇", reply_markup=main_menu())
        return

    kind = state["type"]

    if kind == "username":
        if not text.startswith("@") or len(text) < 5:
            bot.send_message(chat_id, "Введи username в формате @username:")
            return
        state["recipient"] = text
        if "Telegram Stars" in state["product"] or "Premium" in state["product"]:
            payment_menu(chat_id, state)
        else:
            payout_menu(chat_id, state)
        return

    if kind in ("ton_buy", "ton_sell", "stars_sell"):
        try:
            amount = Decimal(text.replace(",", "."))
            if amount <= 0:
                raise ValueError()
        except (InvalidOperation, ValueError):
            bot.send_message(chat_id, "Введи корректное число:")
            return

        if kind == "stars_sell" and amount < 50:
            bot.send_message(chat_id, "Минимум 50 Stars.")
            return

        if kind == "ton_buy":
            price = amount * TON_BUY_RATE
            product = "Покупка TON"
            direction = "username"
        elif kind == "ton_sell":
            price = amount * TON_SELL_RATE
            product = "Продажа TON"
            direction = "wallet"
        else:
            price = amount * Decimal("0.70")
            product = "Продажа Telegram Stars"
            direction = "username"

        new_state = {
            "product": product,
            "amount": str(amount),
            "price": str(round(price, 2))
        }

        if kind == "ton_buy":
            ask(chat_id, f"💰 К оплате: {round(price, 2)} ₴\n\nОтправь свой TON-кошелёк для получения:", {
                "type": "recipient", **new_state
            })
        elif kind == "ton_sell":
            ask(chat_id, f"💰 К выплате: {round(price, 2)} ₴\n\nОтправь свой TON-кошелёк:", {
                "type": "payout_details", **new_state
            })
        else:
            ask(chat_id, f"⭐ К выплате: {round(price, 2)} ₴\n\nОтправь свой @username:", {
                "type": "payout_details", **new_state
            })
        return

    if kind == "recipient":
        state["recipient"] = text
        payment_menu(chat_id, state)
        return

    if kind == "payout_details":
        state["recipient"] = text
        payout_menu(chat_id, state)
        return

    if kind in ("payment", "payout"):
        if text not in ("💳 Monobank", "💎 TON"):
            bot.send_message(chat_id, "Выбери способ кнопкой.")
            return
        state["method"] = text
        if kind == "payment":
            if text == "💳 Monobank":
                info = f"Переведи {state['price']} ₴ на карту:\n{MONO_CARD}"
            else:
                info = f"Переведи {state['price']} ₴ по текущему курсу в TON на кошелёк:\n{TON_WALLET}"
            states[chat_id] = {"type": "proof", **state}
            bot.send_message(chat_id, info + "\n\nПосле оплаты отправь скриншот или текст с подтверждением.", reply_markup=cancel_menu())
        else:
            states[chat_id] = {"type": "payout_proof", **state}
            bot.send_message(chat_id, "Отправь подтверждение или дополнительные данные заказа.", reply_markup=cancel_menu())
        return

    if kind in ("proof", "payout_proof"):
        details = state.get("recipient", "") + " | " + state.get("method", "") + " | "
        if message.photo:
            details += "Пользователь отправил фото"
        else:
            details += text
        finish_order(message, state, details)
        if message.photo:
            bot.forward_message(ADMIN_ID, chat_id, message.message_id)
        return

# =============== АДМИН ===============

@bot.callback_query_handler(func=lambda c: c.data == "admin_orders")
def admin_orders(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return
    with db() as conn:
        orders = conn.execute(
            "SELECT * FROM orders WHERE status='На проверке' ORDER BY id DESC LIMIT 15"
        ).fetchall()

    if not orders:
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "Новых заказов нет.")
        return

    for o in orders:
        m = types.InlineKeyboardMarkup()
        m.add(
            types.InlineKeyboardButton("✅ Выполнен", callback_data=f"done:{o['id']}"),
            types.InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{o['id']}")
        )
        bot.send_message(
            call.message.chat.id,
            f"Заказ #{o['id']}\n"
            f"Пользователь: {o['user_id']}\n"
            f"{o['product']}\n"
            f"Количество: {o['amount']}\n"
            f"Сумма: {o['price']} ₴\n"
            f"Данные: {o['details']}",
            reply_markup=m
        )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith(("done:", "reject:")))
def change_order(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return
    action, order_id = call.data.split(":")
    status = "Выполнен" if action == "done" else "Отклонён"
    with db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not order:
            bot.answer_callback_query(call.id, "Заказ не найден")
            return
        conn.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))

    try:
        bot.send_message(order["user_id"], f"Заказ #{order_id}: {status}.")
        if status == "Выполнен":
            bot.send_message(
                CHANNEL,
                f"✅ Заказ #{order_id} успешно выполнен!\n"
                f"Товар: {order['product']}\n"
                "Спасибо, что выбрали @QoriionShopBot, приходите ещё!"
            )
    except Exception:
        logging.exception("Could not notify user/channel")

    bot.answer_callback_query(call.id, status)
    bot.edit_message_text(
        f"Заказ #{order_id}: {status}",
        call.message.chat.id,
        call.message.message_id
    )

# =============== WEBHOOK ===============

@app.route("/")
def home():
    return "Qoriion Shop is running!"

@app.route("/health")
def health():
    return "OK", 200

@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        update = telebot.types.Update.de_json(
            request.get_data().decode("utf-8")
        )
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        logging.exception("Webhook error")
        return "ERROR", 500

bot.remove_webhook()
bot.set_webhook(url=f"{WEBHOOK_URL}/webhook")
            

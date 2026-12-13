
import os
import sqlite3
import logging
from decimal import Decimal, InvalidOperation
from datetime import datetime
from html import escape

import telebot
from telebot import types
from flask import Flask, request

# ============== SETTINGS ==============

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")

MONO_CARD = os.getenv("MONO_CARD", "Уточнить у администратора")
TON_WALLET = os.getenv("TON_WALLET", "Уточнить у администратора")

TON_BUY_RATE = Decimal(os.getenv("TON_BUY_RATE", "38"))
TON_SELL_RATE = Decimal(os.getenv("TON_SELL_RATE", "38"))

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"
DB_NAME = "shop.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")
if not BASE_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL is missing")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
states = {}

# ============== DATABASE ==============

def connect():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

with connect() as conn:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            created TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product TEXT,
            amount TEXT,
            price TEXT,
            status TEXT,
            details TEXT,
            created TEXT
        )
    """)

def save_user(user):
    with connect() as conn:
        conn.execute("""
            INSERT INTO users(user_id, username, first_name, created)
            VALUES(?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username,
            first_name=excluded.first_name
        """, (
            user.id, user.username or "",
            user.first_name or "",
            datetime.now().isoformat()
        ))

def add_order(user_id, product, amount, price, details):
    with connect() as conn:
        cur = conn.execute("""
            INSERT INTO orders
            (user_id, product, amount, price, status, details, created)
            VALUES(?,?,?,?,?,?,?)
        """, (
            user_id, product, str(amount), str(price),
            "На проверке", details, datetime.now().isoformat()
        ))
        return cur.lastrowid

# ============== DESIGN / MENUS ==============

def menu():
    kb = types.InlineKeyboardMarkup(row_width=3)
    buttons = [
        ("⭐ Купить Stars", "buy_stars"),
        ("💎 Premium", "premium"),
        ("💰 Купить TON", "buy_ton"),
        ("📤 Продать Stars", "sell_stars"),
        ("📥 Продать TON", "sell_ton"),
        ("👤 Профиль", "profile"),
        ("📦 Мои заказы", "orders"),
        ("⭐ Отзывы", "reviews"),
        ("🆘 Поддержка", "support"),
    ]
    kb.add(*[
        types.InlineKeyboardButton(label, callback_data=data)
        for label, data in buttons
    ])
    return kb

def back_button():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⬅️ Главное меню", callback_data="home"))
    return kb

def show_home(chat_id):
    bot.send_message(
        chat_id,
        "🖤 <b>QORIIОN SHOP</b> 🖤\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ Магазин Telegram Stars, Premium и TON.\n\n"
        "Выбери нужный раздел:",
        parse_mode="HTML",
        reply_markup=menu()
    )

def say(chat_id, text, keyboard=None):
    bot.send_message(
        chat_id, text,
        parse_mode="HTML",
        reply_markup=keyboard or back_button()
    )

def ask(chat_id, text, state):
    states[chat_id] = state
    say(chat_id, text)

def money(value):
    return f"{Decimal(str(value)):,.2f}".replace(",", " ")

# ============== START ==============

@bot.message_handler(commands=["start"])
def start(message):
    save_user(message.from_user)
    states.pop(message.chat.id, None)
    show_home(message.chat.id)

# ============== CATALOGS ==============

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
    "3": 659,
    "6": 1100,
    "12": 1800
}

def stars_catalog(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=2)
    for amount, price in STARS.items():
        kb.add(types.InlineKeyboardButton(
            f"⭐ {amount} Stars — {price} ₴",
            callback_data=f"star:{amount}"
        ))
    kb.add(types.InlineKeyboardButton(
        "✏️ Своя сумма", callback_data="star_custom"
    ))
    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад", callback_data="home"
    ))
    say(
        chat_id,
        "⭐ <b>ПОКУПКА TELEGRAM STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выбери количество Stars:",
        kb
    )

def premium_catalog(chat_id):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for months, price in PREMIUM.items():
        kb.add(types.InlineKeyboardButton(
            f"💎 {months} месяцев — {price} ₴",
            callback_data=f"prem:{months}"
        ))
    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад", callback_data="home"
    ))
    say(
        chat_id,
        "💎 <b>TELEGRAM PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выбери срок подписки:",
        kb
    )

# ============== ORDER FLOW ==============

def start_username_order(chat_id, product, amount, price):
    ask(
        chat_id,
        f"🛒 <b>{escape(product)}</b>\n"
        f"💵 Цена: <b>{money(price)} ₴</b>\n\n"
        "Отправь Telegram username получателя в формате @username.",
        {
            "step": "username",
            "product": product,
            "amount": amount,
            "price": str(price)
        }
    )

def payment_choices(chat_id, state):
    states[chat_id] = {"step": "payment", **state}
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("💳 Monobank", callback_data="pay:mono"),
        types.InlineKeyboardButton("💎 TON", callback_data="pay:ton")
    )
    kb.add(types.InlineKeyboardButton("❌ Отмена", callback_data="home"))
    say(chat_id, "💳 <b>ВЫБЕРИ СПОСОБ ОПЛАТЫ</b>", kb)

def payout_choices(chat_id, state):
    states[chat_id] = {"step": "payout", **state}
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("💳 Monobank", callback_data="payout:mono"),
        types.InlineKeyboardButton("💎 TON", callback_data="payout:ton")
    )
    kb.add(types.InlineKeyboardButton("❌ Отмена", callback_data="home"))
    say(chat_id, "💸 <b>КАК ПОЛУЧИТЬ ВЫПЛАТУ?</b>", kb)

def finish_order(message, state, proof):
    order_id = add_order(
        message.from_user.id,
        state["product"],
        state["amount"],
        state["price"],
        state.get("recipient", "") + " | " +
        state.get("method", "") + " | " + proof
    )

    say(
        message.chat.id,
        f"✅ <b>ЗАКАЗ #{order_id} СОЗДАН</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Товар: {escape(state['product'])}\n"
        f"Количество: {escape(str(state['amount']))}\n"
        f"Сумма: <b>{money(state['price'])} ₴</b>\n"
        "Статус: На проверке.\n\n"
        "Администратор проверит заказ вручную.",
        menu()
    )

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("✅ Выполнен", callback_data=f"done:{order_id}"),
        types.InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{order_id}")
    )

    bot.send_message(
        ADMIN_ID,
        f"🆕 <b>ЗАКАЗ #{order_id}</b>\n"
        f"ID: <code>{message.from_user.id}</code>\n"
        f"Товар: {escape(state['product'])}\n"
        f"Количество: {escape(str(state['amount']))}\n"
        f"Сумма: {money(state['price'])} ₴\n"
        f"Данные: {escape(state.get('recipient', ''))}\n"
        f"Способ: {escape(state.get('method', ''))}\n"
        f"Подтверждение: {escape(proof)}",
        parse_mode="HTML",
        reply_markup=kb
    )
    states.pop(message.chat.id, None)

# ============== CALLBACKS ==============

@bot.callback_query_handler(func=lambda c: True)
def callbacks(call):
    uid = call.from_user.id
    chat_id = call.message.chat.id
    data = call.data

    bot.answer_callback_query(call.id)

    if data == "home":
        states.pop(chat_id, None)
        show_home(chat_id)
        return

    if data == "buy_stars":
        stars_catalog(chat_id)
        return

    if data == "premium":
        premium_catalog(chat_id)
        return

    if data.startswith("star:"):
        amount = int(data.split(":")[1])
        start_username_order(
            chat_id, f"{amount} Telegram Stars", amount, STARS[amount]
        )
        return

    if data == "star_custom":
        ask(chat_id, "✏️ Введи количество Stars (минимум 50):", {
            "step": "custom_stars"
        })
        return

    if data.startswith("prem:"):
        months = data.split(":")[1]
        start_username_order(
            chat_id,
            f"Telegram Premium на {months} месяцев",
            months,
            PREMIUM[months]
        )
        return

    if data in ("buy_ton", "sell_ton", "sell_stars"):
        if data == "buy_ton":
            ask(chat_id, f"💰 Курс покупки: {TON_BUY_RATE} ₴ за TON.\n\nВведи количество TON:", {"step": "ton_buy"})
        elif data == "sell_ton":
            ask(chat_id, f"📥 Курс продажи: {TON_SELL_RATE} ₴ за TON.\n\nВведи количество TON:", {"step": "ton_sell"})
        else:
            ask(chat_id, "⭐ Введи количество Stars для продажи (минимум 50):", {"step": "stars_sell"})
        return

    if data == "profile":
        with connect() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM orders WHERE user_id=?", (uid,)
            ).fetchone()[0]
        level = "Новичок" if count == 0 else "Клиент" if count < 3 else "VIP"
        say(
            chat_id,
            "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"ID: <code>{uid}</code>\n"
            f"Имя: {escape(call.from_user.first_name or '')}\n"
            f"Уровень: <b>{level}</b>\n"
            f"Заказов: {count}"
        )
        return

    if data == "orders":
        with connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
                (uid,)
            ).fetchall()
        if not rows:
            say(chat_id, "📦 У тебя пока нет заказов.")
        else:
            result = "📦 <b>МОИ ЗАКАЗЫ</b>\n━━━━━━━━━━━━━━━━━━\n"
            for order in rows:
                result += (
                    f"#{order['id']} — {escape(order['product'])}\n"
                    f"{escape(order['price'])} ₴ · {escape(order['status'])}\n\n"
                )
            say(chat_id, result)
        return

    if data == "reviews":
        say(chat_id, f"⭐ Канал отзывов: {CHANNEL}")
        return

    if data == "support":
        say(chat_id, f"🆘 Поддержка: {SUPPORT}")
        return

    if data.startswith("pay:") or data.startswith("payout:"):
        state = states.get(chat_id)
        if not state:
            say(chat_id, "Сессия заказа истекла. Начни заново.")
            return

        method = data.split(":")[1]
        state["method"] = "Monobank" if method == "mono" else "TON"

        if data.startswith("pay:"):
            if method == "mono":
                info = f"Переведи {state['price']} ₴ на карту:\n{MONO_CARD}"
            else:
                info = f"Переведи сумму {state['price']} ₴ в TON на кошелёк:\n{TON_WALLET}"
            states[chat_id] = {"step": "proof", **state}
            say(chat_id, "💳 <b>ОПЛАТА</b>\n" + escape(info) + "\n\nПосле оплаты отправь скриншот или текст подтверждения.")
        else:
            states[chat_id] = {"step": "payout_proof", **state}
            say(chat_id, "💸 Отправь дополнительные данные или подтверждение для выплаты.")
        return

    if data.startswith(("done:", "reject:")):
        if uid != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа")
            return
        action, order_id = data.split(":")
        status = "Выполнен" if action == "done" else "Отклонён"
        with connect() as conn:
            order = conn.execute(
                "SELECT * FROM orders WHERE id=?", (order_id,)
            ).fetchone()
            if not order:
                return
            conn.execute(
                "UPDATE orders SET status=? WHERE id=?", (status, order_id)
            )
        bot.send_message(order["user_id"], f"Заказ #{order_id}: {status}.")
        if status == "Выполнен":
            try:
                bot.send_message(
                    CHANNEL,
                    f"✅ Заказ #{order_id} выполнен!\n"
                    "Спасибо, что выбрали @QoriionShopBot, приходите ещё!"
                )
            except Exception:
                logging.exception("Channel post failed")
        bot.edit_message_text(
            f"Заказ #{order_id}: {status}",
            chat_id, call.message.message_id
        )
        return

# ============== ADMIN ==============

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📋 Заказы на проверке", callback_data="admin_list"))
    say(message.chat.id, "⚙️ <b>АДМИН-ПАНЕЛЬ</b>", kb)

@bot.callback_query_handler(func=lambda c: c.data == "admin_list")
def admin_list(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE status='На проверке' ORDER BY id DESC LIMIT 20"
        ).fetchall()
    if not rows:
        say(call.message.chat.id, "Новых заказов нет.")
        return
    for order in rows:
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("✅ Выполнен", callback_data=f"done:{order['id']}"),
            types.InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{order['id']}")
        )
        bot.send_message(
            call.message.chat.id,
            f"Заказ #{order['id']}\n"
            f"Пользователь: {order['user_id']}\n"
            f"{escape(order['product'])}\n"
            f"{escape(order['amount'])} / {escape(order['price'])} ₴",
            reply_markup=kb
        )

# ============== TEXT INPUT ==============

@bot.message_handler(content_types=["text", "photo"])
def messages(message):
    chat_id = message.chat.id
    save_user(message.from_user)
    state = states.get(chat_id)
    if not state:
        return

    step = state["step"]
    text = (message.text or "").strip()

    if text.lower() in ("/cancel", "отмена"):
        states.pop(chat_id, None)
        show_home(chat_id)
        return

    if step == "custom_stars":
        try:
            amount = int(text)
            if amount < 50 or amount > 100000:
                raise ValueError()
        except ValueError:
            say(chat_id, "Введи целое число от 50 до 100000.")
            return
        price = round(amount * 0.77)
        start_username_order(chat_id, f"{amount} Telegram Stars", amount, price)
        return

    if step == "username":
        if not text.startswith("@") or len(text) < 5:
            say(chat_id, "Нужен username в формате @username.")
            return
        state["recipient"] = text
        payment_choices(chat_id, state)
        return

    if step in ("ton_buy", "ton_sell", "stars_sell"):
        try:
            amount = Decimal(text.replace(",", "."))
            if amount <= 0:
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            say(chat_id, "Введи корректное положительное число.")
            return

        if step == "stars_sell" and (amount < 50 or amount != amount.to_integral_value()):
            say(chat_id, "Минимум 50 целых Stars.")
            return

        if step == "ton_buy":
            product = "Покупка TON"
            price = amount * TON_BUY_RATE
            prompt = "Отправь свой TON-кошелёк для получения:"
        elif step == "ton_sell":
            product = "Продажа TON"
            price = amount * TON_SELL_RATE
            prompt = "Отправь свой TON-кошелёк:"
        else:
            product = "Продажа Telegram Stars"
            price = amount * Decimal("0.70")
            prompt = "Отправь свой Telegram username:"

        new_state = {
            "product": product,
            "amount": str(amount),
            "price": str(round(price, 2))
        }
        ask(chat_id, f"Сумма: <b>{money(price)} ₴</b>\n\n{prompt}", {
            "step": "recipient", **new_state
        })
        return

    if step == "recipient":
        state["recipient"] = text
        if state["product"] == "Покупка TON":
            payment_choices(chat_id, state)
        else:
            payout_choices(chat_id, state)
        return

    if step == "proof":
        proof = "Фото подтверждения" if message.photo else text
        finish_order(message, state, proof)
        return

    if step == "payout_proof":
        proof = "Данные выплаты: " + ("Фото" if message.photo else text)
        finish_order(message, state, proof)
        return

# ============== WEB SERVER ==============

@app.route("/")
def index():
    return "Qoriion Shop is running", 200

@app.route("/health")
def health():
    return "OK", 200

@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        update = telebot.types.Update.de_json(request.get_data().decode("utf-8"))
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        logging.exception("Webhook processing failed")
        return "ERROR", 500

# ============== START WEBHOOK ==============

bot.remove_webhook()
bot.set_webhook(url=BASE_URL + "/webhook")
logging.info("Qoriion Shop webhook configured: %s/webhook", BASE_URL)
    

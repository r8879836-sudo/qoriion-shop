
import os
import sqlite3
import logging
import html
from datetime import datetime

import telebot
from telebot import types
from flask import Flask, request

# ==================================================
# НАСТРОЙКИ
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))
MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()

TON_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", "38"))
STARS_SELL_RATE = 0.70

CHANNEL = "@Qoriion_Shop"
BOT_USERNAME = "@QoriionShopBot"
SUPPORT = "@qoriion"
DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден")

if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL не найден")

logging.basicConfig(level=logging.INFO)

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

states = {}

# ==================================================
# ТОВАРЫ
# ==================================================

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

# ==================================================
# БАЗА ДАННЫХ
# ==================================================

def connect():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            created_at TEXT
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount TEXT,
            total REAL,
            payment TEXT,
            details TEXT,
            status TEXT DEFAULT 'Ожидает',
            created_at TEXT
        )
        """)


def register(user):
    with connect() as conn:
        conn.execute("""
        INSERT INTO users VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
        username=excluded.username,
        first_name=excluded.first_name
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))


def stats(user_id):
    with connect() as conn:
        completed = conn.execute("""
        SELECT COUNT(*) FROM orders
        WHERE user_id=? AND status='Выполнен'
        """, (user_id,)).fetchone()[0]

        spent = conn.execute("""
        SELECT COALESCE(SUM(total), 0) FROM orders
        WHERE user_id=? AND status='Выполнен' AND total > 0
        """, (user_id,)).fetchone()[0]

        stars = conn.execute("""
        SELECT COALESCE(SUM(CAST(amount AS INTEGER)), 0)
        FROM orders
        WHERE user_id=? AND status='Выполнен'
        AND product='Telegram Stars'
        """, (user_id,)).fetchone()[0]

    if completed >= 25:
        level = "👑 PREMIUM VIP"
    elif completed >= 10:
        level = "💎 VIP КЛИЕНТ"
    elif completed >= 5:
        level = "⭐ ПОСТОЯННЫЙ КЛИЕНТ"
    elif completed >= 1:
        level = "🥇 КЛИЕНТ"
    else:
        level = "🌱 НОВИЧОК"

    return completed, spent, stars, level


def new_order(user, product, amount, total, payment, details):
    with connect() as conn:
        cur = conn.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, total,
         payment, details, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Ожидает', ?)
        """, (
            user.id,
            user.username or "",
            product,
            str(amount),
            total,
            payment,
            details,
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))
        return cur.lastrowid


# ==================================================
# КЛАВИАТУРЫ
# ==================================================

def main_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("⭐ Купить Stars", "💎 Telegram Premium")
    kb.row("💰 Купить TON", "📤 Продать TON")
    kb.row("🔄 Продать Stars", "👤 Профиль")
    kb.row("📦 Мои заказы", "⭐ Отзывы")
    kb.row("🆘 Поддержка", "🧮 Калькулятор")
    return kb


def back_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("⬅️ Главное меню")
    return kb


def payment_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🏦 Monobank", "💎 TON Wallet")
    kb.row("⬅️ Главное меню")
    return kb


def stars_kb():
    kb = types.InlineKeyboardMarkup()
    for amount, price in STARS.items():
        kb.add(types.InlineKeyboardButton(
            f"⭐ {amount} — {price} ₴",
            callback_data=f"stars:{amount}"
        ))
    kb.add(types.InlineKeyboardButton(
        "✏️ Своя сумма",
        callback_data="stars_custom"
    ))
    return kb


def premium_kb():
    kb = types.InlineKeyboardMarkup()
    for period, price in PREMIUM.items():
        kb.add(types.InlineKeyboardButton(
            f"💎 {period} — {price} ₴",
            callback_data=f"premium:{period}"
        ))
    return kb


# ==================================================
# СООБЩЕНИЯ МАГАЗИНА
# ==================================================

def welcome():
    return (
        "🖤 <b>QORII0N SHOP</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ Добро пожаловать в наш магазин!\n\n"
        "⭐ Telegram Stars\n"
        "💎 Telegram Premium\n"
        "💰 Покупка и продажа TON\n"
        "🔄 Выкуп Telegram Stars\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🛡 Быстро • Удобно • Надёжно\n"
        f"💬 Поддержка: {SUPPORT}"
    )


def stars_text():
    result = (
        "⭐ <b>QORII0N SHOP | STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>ПРАЙС TELEGRAM STARS</b>\n\n"
    )
    for amount, price in STARS.items():
        result += f"⭐ {amount:,} Stars — <b>{price} ₴</b>\n".replace(",", " ")
    result += "\n━━━━━━━━━━━━━━━━━━\n👇 Выбери количество:"
    return result


def premium_text():
    result = (
        "💎 <b>QORII0N SHOP | PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>TELEGRAM PREMIUM</b>\n\n"
    )
    for period, price in PREMIUM.items():
        result += f"💎 {period} — <b>{price} ₴</b>\n"
    result += "\n━━━━━━━━━━━━━━━━━━\n👇 Выбери подписку:"
    return result


def ton_text():
    return (
        "💰 <b>ПОКУПКА TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Курс магазина: <b>1 TON = {TON_PRICE:g} ₴</b>\n\n"
        "Введи количество TON:"
    )


def sell_ton_text():
    return (
        "📤 <b>ПРОДАЖА TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Курс выкупа: <b>1 TON = {TON_SELL_PRICE:g} ₴</b>\n\n"
        "Введи количество TON:"
    )


def sell_stars_text():
    return (
        "🔄 <b>ПРОДАЖА STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Выкуп: 100 Stars — <b>{STARS_SELL_RATE * 100:g} ₴</b>\n"
        f"За 1 Star — <b>{STARS_SELL_RATE:g} ₴</b>\n\n"
        "Введи количество Stars:"
    )


# ==================================================
# АДМИНУ — НОВЫЙ ЗАКАЗ
# ==================================================

def send_admin_order(order_id):
    with connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()

    if not order:
        return

    username = "@" + order["username"] if order["username"] else "Не указан"

    text = (
        "🖤 <b>НОВАЯ ЗАЯВКА</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🧾 Заказ: <b>#{order_id}</b>\n"
        f"👤 {html.escape(username)}\n"
        f"🆔 <code>{order['user_id']}</code>\n\n"
        f"📦 {html.escape(order['product'])}\n"
        f"🔢 Количество: {html.escape(order['amount'])}\n"
        f"💵 Сумма: <b>{order['total']:g} ₴</b>\n"
        f"💳 Оплата: {html.escape(order['payment'])}\n"
        f"📝 Данные: <code>{html.escape(order['details'])}</code>\n"
        f"📅 {html.escape(order['created_at'])}"
    )

    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton(
            "✅ Подтвердить",
            callback_data=f"confirm:{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"reject:{order_id}"
        )
    )
    kb.add(types.InlineKeyboardButton(
        "🏁 Выполнено",
        callback_data=f"done:{order_id}"
    ))

    bot.send_message(ADMIN_ID, text, parse_mode="HTML", reply_markup=kb)


def finish_order_request(message, state, details):
    order_id = new_order(
        message.from_user,
        state["product"],
        state["amount"],
        state["total"],
        state["payment"],
        details
    )

    bot.send_message(
        message.chat.id,
        (
            "🖤 <b>ЗАЯВКА СОЗДАНА</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🧾 Номер: <b>#{order_id}</b>\n"
            f"📦 {html.escape(state['product'])}\n"
            f"🔢 {html.escape(str(state['amount']))}\n"
            f"💵 {state['total']:g} ₴\n\n"
            "⏳ Ожидай подтверждения администратора."
        ),
        parse_mode="HTML",
        reply_markup=main_kb()
    )

    send_admin_order(order_id)
    states.pop(message.from_user.id, None)


# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):
    register(message.from_user)
    states.pop(message.from_user.id, None)

    bot.send_message(
        message.chat.id,
        welcome(),
        parse_mode="HTML",
        reply_markup=main_kb()
    )

    bot.send_message(
        message.chat.id,
        stars_text(),
        parse_mode="HTML",
        reply_markup=stars_kb()
    )


# ==================================================
# CALLBACKS
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    uid = call.from_user.id
    data = call.data

    if data.startswith("stars:"):
        amount = int(data.split(":")[1])
        states[uid] = {
            "step": "recipient",
            "product": "Telegram Stars",
            "amount": amount,
            "total": STARS[amount]
        }
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "⭐ Введи username получателя, например @username:",
            reply_markup=back_kb()
        )
        return

    if data == "stars_custom":
        states[uid] = {"step": "custom_stars"}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "✏️ Введи количество Stars (от 50):",
            reply_markup=back_kb()
        )
        return

    if data.startswith("premium:"):
        period = data.split(":", 1)[1]
        states[uid] = {
            "step": "recipient",
            "product": "Telegram Premium",
            "amount": period,
            "total": PREMIUM[period]
        }
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "💎 Введи username получателя, например @username:",
            reply_markup=back_kb()
        )
        return

    if data.startswith(("confirm:", "reject:", "done:")):
        if uid != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return

        action, order_str = data.split(":")
        order_id = int(order_str)

        status = {
            "confirm": "Подтверждён",
            "reject": "Отклонён",
            "done": "Выполнен"
        }[action]

        with connect() as conn:
            conn.execute(
                "UPDATE orders SET status=? WHERE id=?",
                (status, order_id)
            )
            order = conn.execute(
                "SELECT * FROM orders WHERE id=?",
                (order_id,)
            ).fetchone()

        bot.answer_callback_query(call.id, status)

        if order:
            if action == "confirm":
                bot.send_message(
                    order["user_id"],
                    f"✅ Оплата заказа #{order_id} подтверждена. Ожидай выполнения."
                )

            elif action == "reject":
                bot.send_message(
                    order["user_id"],
                    f"❌ Заказ #{order_id} отклонён. Поддержка: {SUPPORT}"
                )

            elif action == "done":
                bot.send_message(
                    order["user_id"],
                    (
                        "🎉 <b>ЗАКАЗ ВЫПОЛНЕН!</b>\n\n"
                        f"Номер: #{order_id}\n"
                        f"Товар: {html.escape(order['product'])}\n\n"
                        "Спасибо за покупку! ❤️"
                    ),
                    parse_mode="HTML",
                    reply_markup=main_kb()
                )

                try:
                    bot.send_message(
                        CHANNEL,
                        (
                            "🖤 <b>QORII0N SHOP</b>\n"
                            "━━━━━━━━━━━━━━━━━━\n"
                            "🎉 Заказ успешно выполнен!\n"
                            f"📦 {html.escape(order['product'])}\n"
                            f"🔢 {html.escape(order['amount'])}\n\n"
                            f"Спасибо, что выбрали {BOT_USERNAME}, приходите ещё! ❤️"
                        ),
                        parse_mode="HTML"
                    )
                except Exception:
                    logging.exception("Ошибка публикации в канал")

        return


# ==================================================
# ОБЩИЙ ОБРАБОТЧИК
# ==================================================

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with connect() as conn:
        orders = conn.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT 15"
        ).fetchall()

    if not orders:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    result = "🖤 <b>АДМИН-ПАНЕЛЬ</b>\n━━━━━━━━━━━━━━━━━━\n"

    for order in orders:
        result += (
            f"\n🧾 #{order['id']}\n"
            f"📦 {html.escape(order['product'])}\n"
            f"💵 {order['total']:g} ₴\n"
            f"📌 {html.escape(order['status'])}\n"
        )

    bot.send_message(message.chat.id, result, parse_mode="HTML")


@bot.message_handler(content_types=["text", "photo"])
def handle(message):
    uid = message.from_user.id
    register(message.from_user)

    text = (message.text or "").strip()

    # ВАЖНО: сначала проверяем меню и сбрасываем старый ввод.
    # Поэтому "Отзывы" и "Поддержка" не превращаются в сумму.

    if text in (
        "⭐ Купить Stars",
        "💎 Telegram Premium",
        "💰 Купить TON",
        "📤 Продать TON",
        "🔄 Продать Stars",
        "👤 Профиль",
        "📦 Мои заказы",
        "⭐ Отзывы",
        "🆘 Поддержка",
        "🧮 Калькулятор",
        "⬅️ Главное меню"
    ):
        states.pop(uid, None)

        if text == "⬅️ Главное меню":
            bot.send_message(
                message.chat.id,
                "🖤 <b>Главное меню QORII0N SHOP</b>\nВыбери раздел:",
                parse_mode="HTML",
                reply_markup=main_kb()
            )

        elif text == "⭐ Купить Stars":
            bot.send_message(
                message.chat.id,
                stars_text(),
                parse_mode="HTML",
                reply_markup=stars_kb()
            )

        elif text == "💎 Telegram Premium":
            bot.send_message(
                message.chat.id,
                premium_text(),
                parse_mode="HTML",
                reply_markup=premium_kb()
            )

        elif text == "💰 Купить TON":
            states[uid] = {"step": "buy_ton"}
            bot.send_message(
                message.chat.id,
                ton_text(),
                parse_mode="HTML",
                reply_markup=back_kb()
            )

        elif text == "📤 Продать TON":
            states[uid] = {"step": "sell_ton"}
            bot.send_message(
                message.chat.id,
                sell_ton_text(),
                parse_mode="HTML",
                reply_markup=back_kb()
            )

        elif text == "🔄 Продать Stars":
            states[uid] = {"step": "sell_stars"}
            bot.send_message(
                message.chat.id,
                sell_stars_text(),
                parse_mode="HTML",
                reply_markup=back_kb()
            )

        elif text == "👤 Профиль":
            completed, spent, stars, level = stats(uid)
            username = "@" + html.escape(message.from_user.username) if message.from_user.username else "Не указан"

            with connect() as conn:
                user = conn.execute(
                    "SELECT created_at FROM users WHERE user_id=?",
                    (uid,)
                ).fetchone()

            bot.send_message(
                message.chat.id,
                (
                    "🖤 <b>ВАШ ПРОФИЛЬ</b>\n"
                    "━━━━━━━━━━━━━━━━━━\n"
                    f"👤 Имя: {html.escape(message.from_user.first_name or '')}\n"
                    f"🆔 ID: <code>{uid}</code>\n"
                    f"🔗 Username: {username}\n\n"
                    f"🏅 Статус: <b>{level}</b>\n"
                    f"📦 Выполнено заказов: <b>{completed}</b>\n"
                    f"⭐ Куплено Stars: <b>{stars}</b>\n"
                    f"💵 Потрачено: <b>{spent:g} ₴</b>\n"
                    f"📅 Регистрация: {html.escape(user['created_at'])}\n"
                    "━━━━━━━━━━━━━━━━━━"
                ),
                parse_mode="HTML",
                reply_markup=main_kb()
            )

        elif text == "📦 Мои заказы":
            with connect() as conn:
                orders = conn.execute(
                    "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
                    (uid,)
                ).fetchall()

            if not orders:
                bot.send_message(
                    message.chat.id,
                    "📦 У тебя пока нет заказов.",
                    reply_markup=main_kb()
                )
            else:
                result = "📦 <b>МОИ ЗАКАЗЫ</b>\n━━━━━━━━━━━━━━━━━━\n"
                for order in orders:
                    result += (
                        f"\n🧾 #{order['id']}\n"
                        f"📦 {html.escape(order['product'])}\n"
                        f"💵 {order['total']:g} ₴\n"
                        f"📌 {html.escape(order['status'])}\n"
                    )
                bot.send_message(
                    message.chat.id,
                    result,
                    parse_mode="HTML",
                    reply_markup=main_kb()
                )

        elif text == "⭐ Отзывы":
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton(
                "⭐ Смотреть отзывы",
                url="https://t.me/Qoriion_Shop"
            ))
            bot.send_message(
                message.chat.id,
                "⭐ <b>ОТЗЫВЫ QORII0N SHOP</b>\n\n"
                "Посмотри отзывы наших покупателей:",
                parse_mode="HTML",
                reply_markup=kb
            )

        elif text == "🆘 Поддержка":
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton(
                "💬 Написать в поддержку",
                url="https://t.me/qoriion"
            ))
            bot.send_message(
                message.chat

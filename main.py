
import os
import html
import sqlite3
import logging
from datetime import datetime

import telebot
from telebot import types
from flask import Flask, request

# ==================================================
# QORII0N SHOP — SETTINGS
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))
MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()

TON_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", "38"))
STARS_SELL_RATE = 0.70

BOT_USERNAME = "@QoriionShopBot"
SUPPORT = "@qoriion"
CHANNEL = "@Qoriion_Shop"
DB = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN missing")
if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL missing")

logging.basicConfig(level=logging.INFO)
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

states = {}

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

MENU_BUTTONS = {
    "⭐ Купить Stars", "💎 Telegram Premium",
    "💰 Купить TON", "📤 Продать TON",
    "🔄 Продать Stars", "👤 Профиль",
    "📦 Мои заказы", "⭐ Отзывы",
    "🆘 Поддержка", "🧮 Калькулятор",
    "⬅️ Главное меню"
}

# ==================================================
# DATABASE
# ==================================================

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            created_at TEXT
        )
        """)
        con.execute("""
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
    with db() as con:
        con.execute("""
        INSERT INTO users(user_id, username, first_name, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
        username=excluded.username,
        first_name=excluded.first_name
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            datetime.now().strftime("%d.%m.%Y")
        ))


def create_order(user, product, amount, total, payment, details):
    with db() as con:
        cur = con.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, total,
         payment, details, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Ожидает', ?)
        """, (
            user.id, user.username or "", product,
            str(amount), total, payment, details,
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))
        return cur.lastrowid


def get_stats(uid):
    with db() as con:
        completed = con.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id=? AND status='Выполнен'",
            (uid,)
        ).fetchone()[0]

        spent = con.execute("""
        SELECT COALESCE(SUM(total), 0) FROM orders
        WHERE user_id=? AND status='Выполнен' AND total>0
        """, (uid,)).fetchone()[0]

        stars = con.execute("""
        SELECT COALESCE(SUM(CAST(amount AS INTEGER)), 0)
        FROM orders WHERE user_id=? AND status='Выполнен'
        AND product='Telegram Stars'
        """, (uid,)).fetchone()[0]

        user = con.execute(
            "SELECT created_at FROM users WHERE user_id=?",
            (uid,)
        ).fetchone()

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

    return completed, spent, stars, level, user["created_at"] if user else "-"


# ==================================================
# KEYBOARDS — TELEGRAM BOT API 9.4
# ==================================================

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(
        types.KeyboardButton("⭐ Купить Stars", style="danger"),
        types.KeyboardButton("💎 Telegram Premium", style="danger")
    )
    kb.row(
        types.KeyboardButton("💰 Купить TON", style="danger"),
        types.KeyboardButton("📤 Продать TON", style="danger")
    )
    kb.row(
        types.KeyboardButton("🔄 Продать Stars", style="danger"),
        types.KeyboardButton("👤 Профиль")
    )
    kb.row(
        types.KeyboardButton("📦 Мои заказы"),
        types.KeyboardButton("⭐ Отзывы")
    )
    kb.row(
        types.KeyboardButton("🆘 Поддержка", style="danger"),
        types.KeyboardButton("🧮 Калькулятор")
    )
    return kb


def back_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row(types.KeyboardButton("⬅️ Главное меню"))
    return kb


def inline_stars():
    kb = types.InlineKeyboardMarkup()
    for amount, price in STARS.items():
        kb.add(types.InlineKeyboardButton(
            f"⭐ {amount} — {price} грн",
            callback_data=f"stars:{amount}",
            style="danger"
        ))
    kb.add(types.InlineKeyboardButton(
        "✏️ Своя кількість",
        callback_data="stars:custom",
        style="danger"
    ))
    return kb


def inline_premium():
    kb = types.InlineKeyboardMarkup()
    for period, price in PREMIUM.items():
        kb.add(types.InlineKeyboardButton(
            f"💎 {period} — {price} грн",
            callback_data=f"premium:{period}",
            style="danger"
        ))
    return kb


def payment_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton(
            "🏦 Monobank", callback_data="pay:mono", style="primary"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet", callback_data="pay:ton", style="primary"
        )
    )
    return kb


def payout_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton(
            "🏦 Monobank", callback_data="payout:mono", style="primary"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet", callback_data="payout:ton", style="primary"
        )
    )
    return kb


# ==================================================
# TEXTS
# ==================================================

def welcome_text():
    return (
        "🖤 <b>QORII0N SHOP</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ Добро пожаловать в магазин!\n\n"
        "⭐ Telegram Stars\n"
        "💎 Telegram Premium\n"
        "💰 TON — покупка и продажа\n"
        "🔄 Выкуп Telegram Stars\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🛡 Быстро • Удобно • Надёжно\n"
        f"💬 Поддержка: {SUPPORT}"
    )


def stars_text():
    text = (
        "⭐ <b>QORII0N SHOP | STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>ПРАЙС TELEGRAM STARS</b>\n\n"
    )
    for amount, price in STARS.items():
        text += f"⭐ {amount} Stars — <b>{price} грн</b>\n"
    return text + "\n━━━━━━━━━━━━━━━━━━\n👇 Обери кількість Stars:"


def premium_text():
    text = (
        "💎 <b>QORII0N SHOP | PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>TELEGRAM PREMIUM</b>\n\n"
    )
    for period, price in PREMIUM.items():
        text += f"💎 {period} — <b>{price} грн</b>\n"
    return text + "\n━━━━━━━━━━━━━━━━━━\n👇 Обери підписку:"


def send_stars(chat_id):
    bot.send_message(
        chat_id, stars_text(),
        parse_mode="HTML",
        reply_markup=inline_stars()
    )


def send_premium(chat_id):
    bot.send_message(
        chat_id, premium_text(),
        parse_mode="HTML",
        reply_markup=inline_premium()
    )


# ==================================================
# ADMIN ORDER
# ==================================================

def send_admin_order(order_id):
    with db() as con:
        order = con.execute(
            "SELECT * FROM orders WHERE id=?", (order_id,)
        ).fetchone()

    if not order:
        return

    username = "@" + order["username"] if order["username"] else "не указан"

    text = (
        "🖤 <b>НОВАЯ ЗАЯВКА</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🧾 Заказ: <b>#{order_id}</b>\n"
        f"👤 {html.escape(username)}\n"
        f"🆔 <code>{order['user_id']}</code>\n\n"
        f"📦 {html.escape(order['product'])}\n"
        f"🔢 Количество: {html.escape(order['amount'])}\n"
        f"💵 Сумма: <b>{order['total']:g} грн</b>\n"
        f"💳 Способ: {html.escape(order['payment'])}\n"
        f"📝 Данные: <code>{html.escape(order['details'])}</code>\n"
        f"📅 {html.escape(order['created_at'])}"
    )

    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton(
            "✅ Подтвердить", callback_data=f"admin:confirm:{order_id}",
            style="success"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить", callback_data=f"admin:reject:{order_id}",
            style="danger"
        )
    )
    kb.add(types.InlineKeyboardButton(
        "🏁 Выполнено", callback_data=f"admin:done:{order_id}",
        style="primary"
    ))

    bot.send_message(ADMIN_ID, text, parse_mode="HTML", reply_markup=kb)


def submit_order(message, state, details):
    order_id = create_order(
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
            f"🔢 Количество: {html.escape(str(state['amount']))}\n"
            f"💵 Сумма: <b>{state['total']:g} грн</b>\n\n"
            "⏳ Ожидай подтверждения администратора."
        ),
        parse_mode="HTML",
        reply_markup=main_keyboard()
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
        welcome_text(),
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )
    send_stars(message.chat.id)


# ==================================================
# CALLBACKS
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    uid = call.from_user.id
    data = call.data

    if data.startswith("stars:"):
        value = data.split(":")[1]

        if value == "custom":
            states[uid] = {"step": "custom_stars"}
            bot.answer_callback_query(call.id)
            bot.send_message(
                call.message.chat.id,
                "✏️ Введи количество Stars (от 50):",
                reply_markup=back_keyboard()
            )
            return

        amount = int(value)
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
            reply_markup=back_keyboard()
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
            reply_markup=back_keyboard()
        )
        return

    if data.startswith("pay:"):
        state = states.get(uid)
        if not state or state.get("step") != "payment":
            bot.answer_callback_query(call.id, "Начни оформление заново.")
            return

        method = data.split(":")[1]
        state["payment"] = "Monobank" if method == "mono" else "TON Wallet"
        state["step"] = "proof"

        if method == "mono":
            details = f"Карта: <code>{html.escape(MONO_CARD or 'Не настроена')}</code>"
        else:
            details = f"Кошелёк: <code>{html.escape(TON_WALLET or 'Не настроен')}</code>"

        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "💳 <b>РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ</b>\n\n"
            f"{details}\n\n"
            "После оплаты отправь фото чека или текстовое подтверждение.",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    if data.startswith("payout:"):
        state = states.get(uid)
        if not state or state.get("step") != "payout_method":
            bot.answer_callback_query(call.id, "Начни оформление заново.")
            return

        method = data.split(":")[1]
        state["payment"] = "Monobank" if method == "mono" else "TON Wallet"
        state["step"] = "payout_details"

        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "✍️ Введи реквизиты для получения выплаты:",
            reply_markup=back_keyboard()
        )
        return

    if data.startswith("admin:"):
        if uid != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return

        _, action, order_str = data.split(":")
        order_id = int(order_str)

        status_map = {
            "confirm": "Подтверждён",
            "reject": "Отклонён",
            "done": "Выполнен"
        }
        status = status_map[action]

        with db() as con:
            con.execute(
                "UPDATE orders SET status=? WHERE id=?",
                (status, order_id)
            )
            order = con.execute(
                "SELECT * FROM orders WHERE id=?", (order_id,)
            ).fetchone()

        bot.answer_callback_query(call.id, status)

        if not order:
            return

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
                    "🎉 <b>ЗАКАЗ ВЫПОЛНЕН!</b>\n"
                    f"Номер: #{order_id}\n"
                    f"Товар: {html.escape(order['product'])}\n\n"
                    "Спасибо за покупку! ❤️"
                ),
                parse_mode="HTML",
                reply_markup=main_keyboard()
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
                logging.exception("Не удалось отправить пост в канал")

        return


# ==================================================
# ADMIN COMMAND
# ==================================================

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db() as con:
        orders = con.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT 20"
        ).fetchall()

    if not orders:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    text = "🖤 <b>АДМИН-ПАНЕЛЬ</b>\n━━━━━━━━━━━━━━━━━━\n"
    for order in orders:
        text += (
            f"\n🧾 #{order['id']} — {html.escape(order['product'])}\n"
            f"💵 {order['total']:g} грн\n"
            f"📌 {html.escape(order['status'])}\n"
        )

    bot.send_message(message.chat.id, text, parse_mode="HTML")


# ==================================================
# MESSAGE HANDLER
# ==================================================

@bot.message_handler(content_types=["text", "photo"])
def handle(message):
    uid = message.from_user.id
    register(message.from_user)
    text = (message.text or "").strip()

    # Сначала проверяем кнопки меню.
    # Старое состояние ввода сразу удаляется.
    if text in MENU_BUTTONS:
        states.pop(uid, None)

        if text == "⬅️ Главное меню":
            bot.send_message(
                message.chat.id,
                "🖤 <b>QORII0N SHOP</b>\nВыбери раздел:",
                parse_mode="HTML",
                reply_markup=main_keyboard()
            )

        elif text == "⭐ Купить Stars":
            send_stars(message.chat.id)

        elif text == "💎 Telegram Premium":
            send_premium(message.chat.id)

        elif text == "💰 Купить TON":
            states[uid] = {"step": "buy_ton"}
            bot.send_message(
                message.chat.id,
                f"💰 <b>ПОКУПКА TON</b>\n\nКурс: 1 TON = {TON_PRICE:g} грн\n\nВведи количество TON:",
                parse_mode="HTML",
                reply_markup=back_keyboard()
            )

        elif text == "📤 Продать TON":
            states[uid] = {"step": "sell_ton"}
            bot.send_message(
                message.chat.id,
                f"📤 <b>ПРОДАЖА TON</b>\n\nКурс выкупа: 1 TON = {TON_SELL_PRICE:g} грн\n\nВведи количество TON:",
                parse_mode="HTML",
                reply_markup=back_keyboard()
            )

        elif text == "🔄 Продать Stars":
            states[uid] = {"step": "sell_stars"}
            bot.send_message(
                message.chat.id,
                f"🔄 <b>ПРОДАЖА STARS</b>\n\nВыкуп: 1 Star = {STARS_SELL_RATE:g} грн\n\nВведи количество Stars:",
                parse_mode="HTML",
                reply_markup=back_keyboard()
            )

        elif text == "👤 Профиль":
            completed, spent, stars, level, created = get_stats(uid)
            username = (
                "@" + html.escape(message.from_user.username)
                if message.from_user.username else "не указан"
            )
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
                    f"💵 Потрачено: <b>{spent:g} грн</b>\n"
                    f"📅 Регистрация: {html.escape(created)}"
                ),
                parse_mode="HTML",
                repl


import os
import html
import sqlite3
import logging
from datetime import datetime

import telebot
from telebot import types
from flask import Flask, request

# =====================================================
# QORII0N SHOP 2.0 — НАСТРОЙКИ
# =====================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))

MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()

# Фиксированный курс магазина, без API
TON_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", "38"))

# Цена выкупа одной звезды
STARS_SELL_RATE = 0.70

BOT_USERNAME = "@QoriionShopBot"
SUPPORT_USERNAME = "qoriion"
CHANNEL = "@Qoriion_Shop"

WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()
DATABASE = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL is missing")

logging.basicConfig(level=logging.INFO)

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# Состояния пользователей
states = {}

# =====================================================
# ПРАЙСЫ
# =====================================================

STARS_PRICES = {
    50: 38,
    100: 77,
    150: 113,
    200: 150,
    500: 300,
    1000: 750,
    5000: 3570
}

PREMIUM_PRICES = {
    "3 месяца": 659,
    "6 месяцев": 1100,
    "12 месяцев": 1800
}

MENU_BUTTONS = {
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
    "⬅️ Главное меню",
    "🔙 Назад",
    "Назад"
}

# =====================================================
# БАЗА ДАННЫХ
# =====================================================

def connect_db():
    con = sqlite3.connect(DATABASE)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with connect_db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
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


def register_user(user):
    with connect_db() as con:
        con.execute("""
        INSERT INTO users
        (user_id, username, first_name, created_at)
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
    with connect_db() as con:
        cur = con.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, total,
         payment, details, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Ожидает', ?)
        """, (
            user.id,
            user.username or "",
            product,
            str(amount),
            float(total),
            payment,
            details,
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))
        return cur.lastrowid


def get_profile(user_id):
    with connect_db() as con:
        user = con.execute(
            "SELECT * FROM users WHERE user_id=?",
            (user_id,)
        ).fetchone()

        completed = con.execute("""
        SELECT COUNT(*) FROM orders
        WHERE user_id=? AND status='Выполнен'
        """, (user_id,)).fetchone()[0]

        spent = con.execute("""
        SELECT COALESCE(SUM(total), 0)
        FROM orders
        WHERE user_id=? AND status='Выполнен' AND total > 0
        """, (user_id,)).fetchone()[0]

        stars = con.execute("""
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

    return user, completed, spent, stars, level


# =====================================================
# КЛАВИАТУРЫ
# =====================================================

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    kb.row(
        "⭐ Купить Stars",
        "💎 Telegram Premium"
    )
    kb.row(
        "💰 Купить TON",
        "📤 Продать TON"
    )
    kb.row(
        "🔄 Продать Stars",
        "👤 Профиль"
    )
    kb.row(
        "📦 Мои заказы",
        "⭐ Отзывы"
    )
    kb.row(
        "🆘 Поддержка",
        "🧮 Калькулятор"
    )

    return kb


def back_keyboard():
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True
    )
    kb.add("⬅️ Главное меню")
    return kb


def stars_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    for amount, price in STARS_PRICES.items():
        kb.add(types.InlineKeyboardButton(
            f"⭐ {amount} — {price} грн",
            callback_data=f"stars_{amount}"
        ))

    kb.add(types.InlineKeyboardButton(
        "✏️ Своя кількість",
        callback_data="stars_custom"
    ))

    return kb


def premium_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=1)

    for period, price in PREMIUM_PRICES.items():
        kb.add(types.InlineKeyboardButton(
            f"💎 {period} — {price} грн",
            callback_data=f"premium_{period}"
        ))

    return kb


def payment_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "🏦 Monobank",
            callback_data="payment_mono"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet",
            callback_data="payment_ton"
        )
    )

    return kb


def payout_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "🏦 Monobank",
            callback_data="payout_mono"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet",
            callback_data="payout_ton"
        )
    )

    return kb


# =====================================================
# СООБЩЕНИЯ И ПРАЙСЫ
# =====================================================

def send_welcome(chat_id):
    bot.send_message(
        chat_id,
        (
            "🖤 <b>QORII0N SHOP</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "✨ Добро пожаловать в наш магазин!\n\n"
            "⭐ Покупка Telegram Stars\n"
            "💎 Telegram Premium\n"
            "💰 Покупка и продажа TON\n"
            "🔄 Выкуп Telegram Stars\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "🛡 Быстро • Удобно • Надёжно\n"
            f"💬 Поддержка: @{SUPPORT_USERNAME}"
        ),
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )


def send_stars(chat_id):
    text = (
        "⭐ <b>QORII0N SHOP | TELEGRAM STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>АКТУАЛЬНЫЙ ПРАЙС</b>\n\n"
    )

    for amount, price in STARS_PRICES.items():
        text += f"⭐ <b>{amount} Stars</b> — {price} грн\n"

    text += (
        "\n━━━━━━━━━━━━━━━━━━\n"
        "👇 Выбери нужное количество:"
    )

    bot.send_message(
        chat_id,
        text,
        parse_mode="HTML",
        reply_markup=stars_keyboard()
    )


def send_premium(chat_id):
    text = (
        "💎 <b>QORII0N SHOP | PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "<b>TELEGRAM PREMIUM</b>\n\n"
    )

    for period, price in PREMIUM_PRICES.items():
        text += f"💎 <b>{period}</b> — {price} грн\n"

    text += (
        "\n━━━━━━━━━━━━━━━━━━\n"
        "👇 Выбери срок подписки:"
    )

    bot.send_message(
        chat_id,
        text,
        parse_mode="HTML",
        reply_markup=premium_keyboard()
    )


# =====================================================
# ОФОРМЛЕНИЕ ЗАКАЗА
# =====================================================

def ask_recipient(chat_id, user_id, product, amount, total):
    states[user_id] = {
        "step": "recipient",
        "product": product,
        "amount": amount,
        "total": total
    }

    bot.send_message(
        chat_id,
        (
            "🖤 <b>ОФОРМЛЕНИЕ ЗАКАЗА</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"📦 Товар: <b>{html.escape(str(product))}</b>\n"
            f"🔢 Количество: <b>{html.escape(str(amount))}</b>\n"
            f"💵 К оплате: <b>{total:g} грн</b>\n\n"
            "✍️ Введи Telegram username получателя.\n"
            "Например: <code>@username</code>"
        ),
        parse_mode="HTML",
        reply_markup=back_keyboard()
    )


def ask_payment(chat_id, user_id):
    state = states.get(user_id)

    if not state:
        return

    state["step"] = "payment"

    bot.send_message(
        chat_id,
        (
            "💳 <b>ВЫБОР СПОСОБА ОПЛАТЫ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"📦 {html.escape(state['product'])}\n"
            f"💵 Сумма: <b>{state['total']:g} грн</b>\n\n"
            "Выбери способ оплаты:"
        ),
        parse_mode="HTML",
        reply_markup=payment_keyboard()
    )


def send_admin_order(order_id):
    with connect_db() as con:
        order = con.execute(
            "SELECT * FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()

    if not order:
        return

    username = (
        "@" + order["username"]
        if order["username"]
        else "не указан"
    )

    text = (
        "🖤 <b>НОВАЯ ЗАЯВКА QORII0N SHOP</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🧾 Заказ: <b>#{order_id}</b>\n"
        f"👤 Username: {html.escape(username)}\n"
        f"🆔 ID: <code>{order['user_id']}</code>\n\n"
        f"📦 Товар: <b>{html.escape(order['product'])}</b>\n"
        f"🔢 Количество: {html.escape(order['amount'])}\n"
        f"💵 Сумма: <b>{order['total']:g} грн</b>\n"
        f"💳 Способ: {html.escape(order['payment'])}\n"
        f"📝 Данные: <code>{html.escape(order['details'])}</code>\n"
        f"📅 {html.escape(order['created_at'])}"
    )

    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "✅ Подтвердить",
            callback_data=f"admin_confirm_{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"admin_reject_{order_id}"
        )
    )

    kb.add(types.InlineKeyboardButton(
        "🏁 Выполнено",
        callback_data=f"admin_done_{order_id}"
    ))

    bot.send_message(
        ADMIN_ID,
        text,
        parse_mode="HTML",
        reply_markup=kb
    )


def finish_order(message, state, details):
    order_id = create_order(
        message.from_user,
        state["product"],
        state["amount"],
        state["total"],
        state.get("payment", "Не указан"),
        details
    )

    bot.send_message(
        message.chat.id,
        (
            "🖤 <b>ЗАЯВКА СОЗДАНА</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"🧾 Номер заказа: <b>#{order_id}</b>\n"
            f"📦 Товар: {html.escape(state['product'])}\n"
            f"🔢 Количество: {html.escape(str(state['amount']))}\n"
            f"💵 Сумма: <b>{state['total']:g} грн</b>\n\n"
            "⏳ Заявка отправлена администратору.\n"
            "Ожидай подтверждения."
        ),
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )

    send_admin_order(order_id)
    states.pop(message.from_user.id, None)


# =====================================================
# СТАРТ И ОТМЕНА
# =====================================================

@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user)
    states.pop(message.from_user.id, None)

    send_welcome(message.chat.id)
    send_stars(message.chat.id)


@bot.message_handler(commands=["cancel"])
def cancel(message):
    states.pop(message.from_user.id, None)

    bot.send_message(
        message.chat.id,
        "❌ Действие отменено. Выбери раздел:",
        reply_markup=main_keyboard()
    )


# =====================================================
# АДМИН-ПАНЕЛЬ
# =====================================================

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with connect_db() as con:
        orders = con.execute("""
        SELECT * FROM orders
        ORDER BY id DESC
        LIMIT 20
        """).fetchall()

    if not orders:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    result = "🖤 <b>АДМИН-ПАНЕЛЬ</b>\n━━━━━━━━━━━━━━━━━━\n"

    for order in orders:
        result += (
            f"\n🧾 <b>#{order['id']}</b>\n"
            f"📦 {html.escape(order['product'])}\n"
            f"💵 {order['total']:g} грн\n"
            f"📌 {html.escape(order['status'])}\n"
        )

    bot.send_message(
        message.chat.id,
        result,
        parse_mode="HTML"
    )


# =====================================================
# CALLBACKS
# =====================================================

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    uid = call.from_user.id
    data = call.data

    # ---------- Stars ----------

    if data.startswith("stars_"):
        value = data.replace("stars_", "")

        if value == "custom":
            states[uid] = {"step": "custom_stars"}
            bot.answer_callback_query(call.id)

            bot.send_message(
                call.message.chat.id,
                "✏️ Введи количество Stars от 50:",
                reply_markup=back_keyboard()
            )
            return

        amount = int(value)
        price = STARS_PRICES[amount]

        bot.answer_callback_query(call.id)

        ask_recipient(
            call.message.chat.id,
            uid,
            "Telegram Stars",
            amount,
            price
        )
        return

    # ---------- Premium ----------

    if data.startswith("premium_"):
        period = data.replace("premium_", "")
        price = PREMIUM_PRICES.get(period)

        if price is None:
            bot.answer_callback_query(call.id, "Ошибка тарифа.")
            return

        bot.answer_callback_query(call.id)

        ask_recipient(
            call.message.chat.id,
            uid,
            "Telegram Premium",
            period,
            price
        )
        return

    # ---------- Оплата покупки ----------

    if data.startswith("payment_"):
        state = states.get(uid)

        if not state or state.get("step") != "payment":
            bot.answer_callback_query(
                call.id,
                "Начни оформление заново."
            )
            return

        method = data.replace("payment_", "")

        if method == "mono":
            state["payment"] = "Monobank"
            card = MONO_CARD or "Реквизиты не настроены"

            payment_text = (
                "🏦 <b>ОПЛАТА MONOBANK</b>\n\n"
                f"Карта: <code>{html.escape(card)}</code>"
            )

        elif method == "ton":
            state["payment"] = "TON Wallet"
            wallet = TON_WALLET or "Кошелёк не настроен"

            payment_text = (
                "💎 <b>ОПЛАТА TON WALLET</b>\n\n"
                f"Кошелёк: <code>{html.escape(wallet)}</code>"
            )

        else:
            bot.answer_callback_query(call.id, "Неизвестный способ.")
            return

        state["step"] = "proof"
        bot.answer_callback_query(call.id)

        bot.send_message(
            call.message.chat.id,
            (
                payment_text +
                "\n\n━━━━━━━━━━━━━━━━━━\n"
                "После оплаты отправь фото чека или текстовое подтверждение."
            ),
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    # ---------- Способ выплаты ----------

    if data.startswith("payout_"):
        state = states.get(uid)

        if not state or state.get("step") != "payout_method":
            bot.answer_callback_query(
                call.id,
                "Начни оформление заново."
            )
            return

        method = data.replace("payout_", "")

        state["payment"] = (
            "Monobank" if method == "mono" else "TON Wallet"
        )
        state["step"] = "payout_details"

        bot.answer_callback_query(call.id)

        bot.send_message(
            call.message.chat.id,
            (
                "💳 <b>РЕКВИЗИТЫ ДЛЯ ВЫПЛАТЫ</b>\n\n"
                f"Способ: <b>{state['payment']}</b>\n\n"
                "✍️ Отправь свои реквизиты одним сообщением."
            ),
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    # ---------- Администратор ----------

    if data.startswith("admin_"):
        if uid != ADMIN_ID:
            bot.answer_callback_query(
                call.id,
                "Нет доступа.",
                show_alert=True
            )
            return

        parts = data.split("_")
        action = parts[1]
        order_id = int(parts[2])

        statuses = {
            "confirm": "Подтверждён",
            "reject": "Отклонён",
            "done": "Выполнен"
        }

        status = statuses.get(action)

        if not status:
            bot.answer_callback_query(call.id, "Ошибка.")
            return

        with connect_db() as con:
            con.execute(
                "UPDATE orders SET status=? WHERE id=?",
                (status, order_id)
            )
            order = con.execute(
                "SELECT * FROM orders WHERE id=?",
                (order_id,)
            ).fetchone()

        bot.answer_callback_query(call.id, status)

        if not order:
            return

        try:
            if action == "confirm":
                bot.send_message(
                    order["user_id"],
                    f"✅ Оплата заказа #{order_id} подтверждена."
                )

            elif action == "reject":
                bot.send_message(
                    order["user_id"],
                    f"❌ Заказ #{order_id} отклонён. Поддержка: @{SUPPORT_USERNAME}"
                )

            elif action == "done":
                bot.send_message(
                    order["user_id"],
                    (
                        "🎉 <b>ЗАКАЗ ВЫПОЛНЕН!</b>\n\n"
                        f"🧾 Номер: #{order_id}\n"
                        f"📦 {html.escape(order['product'])}\n\n"
                        "Спасибо за покупку! ❤️"
                    ),
                    parse_mode="HTML",
                    reply_markup=main_keyboard()
                )

                # Анонимный пост в канал
                bot.send_message(
                    CHANNEL,
                    (
                        "🖤 <b>QORII0N SHOP</b>\n"
                        "━━━━━━━━━━━━━━━━━━\n\n"
                        "🎉 Новый заказ успешно выполнен!\n"
                        f"📦 {html.escape(order['product'])}\n"
                        f"🔢 {html.escape(order['amount'])}\n\n"
                        f"Спасибо, что выбрали {BOT_USERNAME}, приходите ещё! ❤️"
                    ),
                    parse_mode

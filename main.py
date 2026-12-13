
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

CHANNEL = "@Qoriion_Shop"
BOT_USERNAME = "@QoriionShopBot"
SUPPORT = "@qoriion"

TON_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", "38"))
STARS_SELL_PRICE = 0.70

DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в переменных Render")

if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL не найден в Render")

logging.basicConfig(level=logging.INFO)

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# Состояния пользователей
user_states = {}

# ==================================================
# БАЗА ДАННЫХ
# ==================================================

def db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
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


def register_user(user):
    with db() as conn:
        conn.execute("""
            INSERT INTO users (user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))


def create_order(user, product, amount, total, payment, details):
    with db() as conn:
        cur = conn.execute("""
            INSERT INTO orders
            (user_id, username, product, amount, total,
             payment, details, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user.id,
            user.username or "",
            product,
            str(amount),
            float(total),
            payment,
            details,
            "Ожидает",
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))
        return cur.lastrowid


def get_user_stats(user_id):
    with db() as conn:
        orders = conn.execute("""
            SELECT COUNT(*) AS count
            FROM orders
            WHERE user_id=? AND status='Выполнен'
        """, (user_id,)).fetchone()["count"]

        spent = conn.execute("""
            SELECT COALESCE(SUM(total), 0) AS total
            FROM orders
            WHERE user_id=? AND status='Выполнен' AND total > 0
        """, (user_id,)).fetchone()["total"]

        stars = conn.execute("""
            SELECT COALESCE(SUM(CAST(amount AS INTEGER)), 0) AS total
            FROM orders
            WHERE user_id=? AND status='Выполнен'
            AND product LIKE '%Stars%'
        """, (user_id,)).fetchone()["total"]

    if orders >= 25:
        level = "👑 Premium VIP"
    elif orders >= 10:
        level = "💎 VIP клиент"
    elif orders >= 5:
        level = "⭐ Постоянный клиент"
    elif orders >= 1:
        level = "🥇 Клиент"
    else:
        level = "🌱 Новичок"

    return orders, spent, stars, level


# ==================================================
# КЛАВИАТУРЫ
# ==================================================

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)

    kb.row("⭐ Купить Stars", "💎 Premium")
    kb.row("💰 Купить TON", "📤 Продать TON")
    kb.row("🔄 Продать Stars", "🧮 Калькулятор")
    kb.row("👤 Профиль", "📦 Мои заказы")
    kb.row("⭐ Отзывы", "🆘 Поддержка")

    return kb


def back_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("⬅️ Главное меню")
    return kb


def payment_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("🏦 Monobank", "💎 TON Wallet")
    kb.row("⬅️ Главное меню")
    return kb


def stars_keyboard():
    kb = types.InlineKeyboardMarkup()

    products = [
        (50, 38),
        (100, 77),
        (150, 113),
        (200, 150),
        (500, 300),
        (1000, 750),
        (5000, 3570)
    ]

    for amount, price in products:
        kb.add(types.InlineKeyboardButton(
            f"⭐ {amount} Stars — {price} ₴",
            callback_data=f"stars:{amount}:{price}"
        ))

    return kb


def premium_keyboard():
    kb = types.InlineKeyboardMarkup()

    products = [
        ("3 месяца", 659),
        ("6 месяцев", 1100),
        ("12 месяцев", 1800)
    ]

    for title, price in products:
        kb.add(types.InlineKeyboardButton(
            f"💎 {title} — {price} ₴",
            callback_data=f"premium:{title}:{price}"
        ))

    return kb


# ==================================================
# ОФОРМЛЕНИЕ СООБЩЕНИЙ
# ==================================================

def send_menu(message, text):
    bot.send_message(
        message.chat.id,
        text,
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )


def welcome_text():
    return (
        "🖤 <b>QORII0N SHOP</b> 🖤\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✨ Добро пожаловать в премиальный магазин!\n\n"
        "⭐ Telegram Stars\n"
        "💎 Telegram Premium\n"
        "💰 Покупка и продажа TON\n"
        "🔄 Продажа Stars\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🛡 Быстро • Удобно • Надёжно\n"
        "💬 Поддержка: " + SUPPORT
    )


def stars_price_text():
    return (
        "🖤 <b>QORII0N SHOP | STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "⭐ <b>ПРАЙС НА TELEGRAM STARS</b>\n\n"
        "⭐ 50 Stars — <b>38 ₴</b>\n"
        "⭐ 100 Stars — <b>77 ₴</b>\n"
        "⭐ 150 Stars — <b>113 ₴</b>\n"
        "⭐ 200 Stars — <b>150 ₴</b>\n"
        "⭐ 500 Stars — <b>300 ₴</b>\n"
        "⭐ 1 000 Stars — <b>750 ₴</b>\n"
        "⭐ 5 000 Stars — <b>3 570 ₴</b>\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 <b>Выбери нужное количество:</b>"
    )


def premium_price_text():
    return (
        "🖤 <b>QORII0N SHOP | PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💎 <b>TELEGRAM PREMIUM</b>\n\n"
        "💎 3 месяца — <b>659 ₴</b>\n"
        "💎 6 месяцев — <b>1 100 ₴</b>\n"
        "💎 12 месяцев — <b>1 800 ₴</b>\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 <b>Выбери подписку:</b>"
    )


def ton_price_text():
    return (
        "🖤 <b>QORII0N SHOP | TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💰 <b>ПОКУПКА TON</b>\n\n"
        f"💎 Курс магазина: <b>1 TON = {TON_PRICE:g} ₴</b>\n\n"
        "Можно указать любое количество TON.\n"
        "Бот рассчитает стоимость автоматически.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✍️ Введи количество TON:"
    )


def sell_ton_text():
    return (
        "🖤 <b>QORII0N SHOP | TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📤 <b>ПРОДАЖА TON</b>\n\n"
        f"💎 Курс выкупа: <b>1 TON = {TON_SELL_PRICE:g} ₴</b>\n\n"
        "Можно продать любое количество TON.\n"
        "Бот рассчитает сумму выплаты.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✍️ Введи количество TON:"
    )


def sell_stars_text():
    return (
        "🖤 <b>QORII0N SHOP | SELL STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🔄 <b>ПРОДАЖА TELEGRAM STARS</b>\n\n"
        f"⭐ Выкуп: <b>100 Stars = {STARS_SELL_PRICE * 100:g} ₴</b>\n"
        f"⭐ За 1 Star — <b>{STARS_SELL_PRICE:g} ₴</b>\n\n"
        "Количество может быть любым.\n"
        "После заявки администратор проверит перевод.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "✍️ Введи количество Stars:"
    )


# ==================================================
# ОТПРАВКА ЗАЯВКИ АДМИНУ
# ==================================================

def notify_admin(order_id):
    with db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()

    if not order:
        return

    username = (
        "@" + html.escape(order["username"])
        if order["username"] else "Не указан"
    )

    text = (
        "🖤 <b>НОВАЯ ЗАЯВКА QORII0N SHOP</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🧾 Заказ: <b>#{order['id']}</b>\n"
        f"👤 Пользователь: {username}\n"
        f"🆔 ID: <code>{order['user_id']}</code>\n\n"
        f"📦 Товар: <b>{html.escape(order['product'])}</b>\n"
        f"🔢 Количество: <b>{html.escape(order['amount'])}</b>\n"
        f"💵 Сумма: <b>{order['total']:g} ₴</b>\n"
        f"💳 Способ: <b>{html.escape(order['payment'])}</b>\n"
        f"📝 Данные: <code>{html.escape(order['details'] or '—')}</code>\n"
        f"📅 Дата: {html.escape(order['created_at'])}\n"
        "━━━━━━━━━━━━━━━━━━"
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

    bot.send_message(
        ADMIN_ID,
        text,
        parse_mode="HTML",
        reply_markup=kb
    )


def create_customer_order(message, product, amount, total, payment, details):
    order_id = create_order(
        message.from_user,
        product,
        amount,
        total,
        payment,
        details
    )

    bot.send_message(
        message.chat.id,
        (
            "🖤 <b>ЗАЯВКА СОЗДАНА!</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🧾 Номер заказа: <b>#{order_id}</b>\n"
            f"📦 Товар: <b>{html.escape(product)}</b>\n"
            f"🔢 Количество: <b>{html.escape(str(amount))}</b>\n"
            f"💵 Сумма: <b>{total:g} ₴</b>\n\n"
            "⏳ Заявка отправлена администратору.\n"
            "Ожидай подтверждения.\n"
            "━━━━━━━━━━━━━━━━━━"
        ),
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )

    notify_admin(order_id)


# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):
    register_user(message.from_user)
    user_states.pop(message.from_user.id, None)

    bot.send_message(
        message.chat.id,
        welcome_text(),
        parse_mode="HTML",
        reply_markup=main_keyboard()
    )

    # Прайс отправляется отдельным сообщением в чат
    bot.send_message(
        message.chat.id,
        stars_price_text(),
        parse_mode="HTML",
        reply_markup=stars_keyboard()
    )


# ==================================================
# CALLBACK-КНОПКИ
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    data = call.data
    user_id = call.from_user.id

    if data.startswith("stars:"):
        _, amount, price = data.split(":")
        user_states[user_id] = {
            "step": "stars_username",
            "amount": amount,
            "total": float(price),
            "product": "Telegram Stars"
        }

        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "⭐ <b>Покупка Stars</b>\n\n"
            "Введи Telegram username получателя.\n"
            "Например: <code>@username</code>",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )

    elif data.startswith("premium:"):
        _, period, price = data.split(":")
        user_states[user_id] = {
            "step": "premium_username",
            "amount": period,
            "total": float(price),
            "product": "Telegram Premium"
        }

        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "💎 <b>Покупка Premium</b>\n\n"
            "Введи Telegram username получателя.\n"
            "Например: <code>@username</code>",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )

    elif data.startswith("confirm:"):
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return

        order_id = int(data.split(":")[1])

        with db() as conn:
            conn.execute(
                "UPDATE orders SET status='Подтверждён' WHERE id=?",
                (order_id,)
            )

        bot.answer_callback_query(call.id, "Заказ подтверждён")
        bot.send_message(
            ADMIN_ID,
            f"✅ Заказ #{order_id} подтверждён."
        )

        with db() as conn:
            order = conn.execute(
                "SELECT user_id FROM orders WHERE id=?",
                (order_id,)
            ).fetchone()

        if order:
            bot.send_message(
                order["user_id"],
                f"✅ Оплата по заказу #{order_id} подтверждена!\n"
                "Ожидай выполнения заказа."
            )

    elif data.startswith("reject:"):
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return

        order_id = int(data.split(":")[1])

        with db() as conn:
            conn.execute(
                "UPDATE orders SET status='Отклонён' WHERE id=?",
                (order_id,)
            )
            order = conn.execute(
                "SELECT user_id FROM orders WHERE id=?",
                (order_id,)
            ).fetchone()

        bot.answer_callback_query(call.id, "Заявка отклонена")

        if order:
            bot.send_message(
                order["user_id"],
                f"❌ Заявка #{order_id} отклонена.\n"
                f"Если есть вопросы, напиши {SUPPORT}."
            )

    elif data.startswith("done:"):
        if user_id != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа", show_alert=True)
            return

        order_id = int(data.split(":")[1])

        with db() as conn:
            conn.execute(
                "UPDATE orders SET status='Выполнен' WHERE id=?",
                (order_id,)
            )
            order = conn.execute(
                "SELECT * FROM orders WHERE id=?",
                (order_id,)
            ).fetchone()

        bot.answer_callback_query(call.id, "Заказ выполнен")

        if order:
            bot.send_message(
                order["user_id"],
                (
                    "🎉 <b>ЗАКАЗ ВЫПОЛНЕН!</b>\n\n"
                    f"🧾 Заказ: #{order_id}\n"
                    f"📦 {html.escape(order['product'])}\n\n"
                    "Спасибо за покупку! 🖤"
                ),
                parse_mode="HTML",
                reply_markup=main_keyboard()
            )

            # Анонимная публикация в канал
            try:
                bot.send_message(
                    CHANNEL,
                    (
                        "🖤 <b>QORII0N SHOP</b>\n"
                        "━━━━━━━━━━━━━━━━━━\n"
                        f"🎉 Заказ #{order_id} успешно выполнен!\n"
                        f"📦 {html.escape(order['product'])}\n"
                        f"🔢 Количество: {html.escape(order['amount'])}\n\n"
                        "Спасибо, что выбрали "
                        f"{BOT_USERNAME}, приходите ещё! ❤️"
                    ),
                    parse_mode="HTML"
                )
            except Exception:
                logging.exception("Не удалось отправить пост в канал")


# ==================================================
# АДМИН-ПАНЕЛЬ
# ==================================================

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db() as conn:
        orders = conn.execute("""
            SELECT * FROM orders
            ORDER BY id DESC LIMIT 15
        """).fetchall()

    if not orders:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    text = "🖤 <b>QORII0N SHOP | АДМИН-ПАНЕЛЬ</b>\n"
    text += "━━━━━━━━━━━━━━━━━━\n"

    for order in orders:
        text += (
            f"\n🧾 <b>#{order['id']}</b>\n"
            f"📦 {html.escape(order['product'])}\n"
            f"💵 {order['total']:g} ₴\n"
            f"📌 {html.escape(order['status'])}\n"
            f"👤 ID: <code>{order['user_id']}</code>\n"
        )

    bot.send_message(
        message.chat.id,
        text,
        parse_mode="HTML"
    )


# ==================================================
# ОБРАБОТКА СООБЩЕНИЙ
# ==================================================

@bot.message_handler(content_types=["text", "photo"])
def handle_message(message):
    register_user(message.from_user)

    user_id = message.from_user.id
    text = (message.text or "").strip()

    if text == "⬅️ Главное меню":
        user_states.pop(user_id, None)
        bot.send_message(
            message.chat.id,
            "🖤 <b>Главное меню QORII0N SHOP</b>\nВыбери нужный раздел:",
            parse_mode="HTML",
            reply_markup=main_keyboard()
        )
        return

    # ------------------------------
    # МЕНЮ
    # ------------------------------

    if text == "⭐ Купить Stars":
        bot.send_message(
            message.chat.id,
            stars_price_text(),
            parse_mode="HTML",
            reply_markup=stars_keyboard()
        )
        return

    if text == "💎 Premium":
        bot.send_message(
            message.chat.id,
            premium_price_text(),
            parse_mode="HTML",
            reply_markup=premium_keyboard()
        )
        return

    if text == "💰 Купить TON":
        user_states[user_id] = {"step": "buy_ton_amount"}
        bot.send_message(
            message.chat.id,
            ton_price_text(),
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    if text == "📤 Продать TON":
        user_states[user_id] = {"step": "sell_ton_amount"}
        bot.send_message(
            message.chat.id,
            sell_ton_text(),
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    if text == "🔄 Продать Stars":
        user_states[user_id] = {"step": "sell_stars_amount"}
        bot.send_message(
            message.chat.id,
            sell_stars_text(),
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    if text == "🧮 Калькулятор":
        user_states[user_id] = {"step": "calculator"}
        bot.send_message(
            message.chat.id,
            "🧮 <b>КАЛЬКУЛЯТОР TON</b>\n\n"
            f"Курс магазина: 1 TON = {TON_PRICE:g} ₴\n\n"
            "Введи количество TON:",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    if text == "👤 Профиль":
        orders, spent, stars, level = get_user_stats(user_id)

        username = (
            "@" + html.escape(message.from_user.username)
            if message.from_user.username else "Не указан"
        )

        bot.send_message(
          


import os
import sqlite3
import logging
import html
import telebot

from telebot import types
from flask import Flask, request, abort

# ==================================================
# QORIIION SHOP — НАСТРОЙКИ
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))

MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"

TON_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", str(TON_PRICE)))
SELL_STARS_RATE = 0.70

DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL is missing")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

states = {}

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

GOLD = "━━━━━━━━━━━━━━━━━━"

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
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            kind TEXT,
            description TEXT,
            amount REAL,
            total REAL,
            method TEXT,
            details TEXT,
            status TEXT DEFAULT 'Новая заявка',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)


def register_user(user):
    username = user.username or ""
    first_name = user.first_name or ""

    with db() as conn:
        conn.execute("""
        INSERT INTO users (user_id, username, first_name)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            username=excluded.username,
            first_name=excluded.first_name
        """, (user.id, username, first_name))


def create_order(user_id, kind, description, amount,
                 total, method="", details=""):
    with db() as conn:
        cur = conn.execute("""
        INSERT INTO orders
        (user_id, kind, description, amount, total, method, details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, kind, description, amount,
            total, method, details
        ))
        return cur.lastrowid


def get_order(order_id):
    with db() as conn:
        return conn.execute(
            "SELECT * FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()


def update_order(order_id, status):
    with db() as conn:
        conn.execute(
            "UPDATE orders SET status=? WHERE id=?",
            (status, order_id)
        )


def get_user_stats(user_id):
    with db() as conn:
        completed = conn.execute("""
        SELECT COUNT(*) AS count
        FROM orders
        WHERE user_id=? AND status='Выполнен'
        """, (user_id,)).fetchone()["count"]

        spent = conn.execute("""
        SELECT COALESCE(SUM(total), 0) AS total
        FROM orders
        WHERE user_id=?
        AND status='Выполнен'
        AND kind IN ('Покупка Stars', 'Покупка Premium', 'Покупка TON')
        """, (user_id,)).fetchone()["total"]

        stars = conn.execute("""
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM orders
        WHERE user_id=?
        AND status='Выполнен'
        AND kind='Покупка Stars'
        """, (user_id,)).fetchone()["total"]

    return completed, spent, stars


def get_level(completed):
    if completed >= 25:
        return "👑 Premium VIP"
    if completed >= 10:
        return "💎 VIP"
    if completed >= 5:
        return "🔥 Постоянный"
    if completed >= 1:
        return "⭐ Клиент"
    return "🌱 Новичок"


# ==================================================
# КРАСИВОЕ ОФОРМЛЕНИЕ
# ==================================================

def main_menu():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)

    kb.row("⭐ Купить Stars", "💎 Купить Premium")
    kb.row("💠 Купить TON", "💰 Продать TON")
    kb.row("💸 Продать Stars", "🧮 Калькулятор")
    kb.row("👤 Профиль", "📦 Мои покупки")
    kb.row("⭐ Отзывы", "🆘 Поддержка")

    return kb


def payment_keyboard():
    kb = types.InlineKeyboardMarkup()

    kb.row(
        types.InlineKeyboardButton(
            "💳 Monobank",
            callback_data="pay_mono"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet",
            callback_data="pay_ton"
        )
    )

    kb.add(types.InlineKeyboardButton(
        "↩️ Отмена",
        callback_data="cancel"
    ))

    return kb


def admin_keyboard(order_id):
    kb = types.InlineKeyboardMarkup()

    kb.row(
        types.InlineKeyboardButton(
            "✅ Оплата получена",
            callback_data=f"paid_{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"reject_{order_id}"
        )
    )

    kb.add(types.InlineKeyboardButton(
        "📦 Заказ выполнен",
        callback_data=f"done_{order_id}"
    ))

    return kb


def back_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add("↩️ Назад")
    return kb


def welcome_text():
    lines = "\n".join(
        f"⭐ {amount} Stars — <b>{price} грн</b>"
        for amount, price in STARS_PRICES.items()
    )

    return (
        "🖤 <b>Q O R I I O N   S H O P</b> ✨\n"
        f"{GOLD}\n"
        "Добро пожаловать в премиальный магазин!\n\n"
        "⭐ Telegram Stars\n"
        "💎 Telegram Premium\n"
        "💠 TON / Gram\n\n"
        "<b>⭐ ПРАЙС STARS</b>\n"
        f"{lines}\n\n"
        f"{GOLD}\n"
        "💎 <b>ПОДДЕРЖКА:</b> "
        f"{SUPPORT}\n"
        "<i>Выбери нужный раздел в меню ниже.</i>"
    )


def stars_catalog_text():
    lines = "\n".join(
        f"⭐ {amount} Stars — <b>{price} грн</b>"
        for amount, price in STARS_PRICES.items()
    )

    return (
        "🖤 <b>QORIIION SHOP</b>\n"
        f"{GOLD}\n"
        "⭐ <b>ПОКУПКА TELEGRAM STARS</b>\n\n"
        f"{lines}\n\n"
        f"{GOLD}\n"
        "Выбери нужное количество:"
    )


def premium_catalog_text():
    lines = "\n".join(
        f"💎 {period} — <b>{price} грн</b>"
        for period, price in PREMIUM_PRICES.items()
    )

    return (
        "🖤 <b>QORIIION SHOP</b>\n"
        f"{GOLD}\n"
        "💎 <b>TELEGRAM PREMIUM</b>\n\n"
        f"{lines}\n\n"
        f"{GOLD}\n"
        "Выбери подходящий тариф:"
    )


def start_payment(uid, data):
    data["step"] = "payment_method"
    states[uid] = data

    bot.send_message(
        uid,
        "🖤 <b>ОФОРМЛЕНИЕ ЗАКАЗА</b>\n"
        f"{GOLD}\n"
        f"📦 {html.escape(str(data['description']))}\n"
        f"💰 К оплате: <b>{data['total']:.2f} грн</b>\n\n"
        "Выбери способ оплаты:",
        parse_mode="HTML",
        reply_markup=payment_keyboard()
    )


# ==================================================
# ПРОФИЛЬ
# ==================================================

def send_profile(uid):
    with db() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE user_id=?",
            (uid,)
        ).fetchone()

    completed, spent, stars = get_user_stats(uid)

    username = user["username"] if user else ""
    first_name = user["first_name"] if user else "Пользователь"

    if username:
        user_display = "@" + html.escape(username)
    else:
        user_display = html.escape(first_name)

    level = get_level(completed)

    text = (
        "🖤 <b>QORIIION SHOP</b>\n"
        f"{GOLD}\n"
        "👤 <b>ПРОФИЛЬ КЛИЕНТА</b>\n\n"
        f"👋 Пользователь: {user_display}\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"🏆 Статус: <b>{level}</b>\n\n"
        f"📦 Выполнено заказов: <b>{completed}</b>\n"
        f"💰 Потрачено: <b>{spent:.2f} грн</b>\n"
        f"⭐ Куплено Stars: <b>{stars:g}</b>\n\n"
        f"{GOLD}\n"
        "🏅 <b>УРОВНИ КЛИЕНТОВ</b>\n\n"
        "🌱 Новичок — 0 заказов\n"
        "⭐ Клиент — от 1 заказа\n"
        "🔥 Постоянный — от 5 заказов\n"
        "💎 VIP — от 10 заказов\n"
        "👑 Premium VIP — от 25 заказов\n\n"
        "<i>Статус обновляется после выполнения заказа.</i>"
    )

    bot.send_message(uid, text, parse_mode="HTML")


# ==================================================
# ЗАКАЗЫ И АДМИН
# ==================================================

def notify_admin(order_id, proof=None):
    order = get_order(order_id)

    if not order:
        return

    message = (
        "🖤 <b>НОВАЯ ЗАЯВКА QORIIION SHOP</b>\n"
        f"{GOLD}\n"
        f"🆔 Заказ: <b>#{order_id}</b>\n"
        f"👤 ID клиента: <code>{order['user_id']}</code>\n"
        f"📌 Тип: {html.escape(order['kind'])}\n"
        f"📦 Товар: {html.escape(order['description'])}\n"
        f"🔢 Количество: {order['amount']}\n"
        f"💰 Сумма: <b>{order['total']:.2f} грн</b>\n"
        f"💳 Способ: {html.escape(order['method'] or '')}\n"
        f"📝 Данные: {html.escape(order['details'] or '')}\n"
        f"📍 Статус: {html.escape(order['status'])}"
    )

    bot.send_message(
        ADMIN_ID,
        message,
        parse_mode="HTML",
        reply_markup=admin_keyboard(order_id)
    )

    if proof and proof.content_type == "photo":
        try:
            bot.forward_message(
                ADMIN_ID,
                proof.chat.id,
                proof.message_id
            )
        except Exception:
            logging.exception("Не удалось переслать квитанцию")


def create_receipt_order(message):
    uid = message.from_user.id
    data = states.get(uid)

    if not data or data.get("step") != "receipt":
        return False

    order_id = create_order(
        uid,
        data["kind"],
        data["description"],
        data["amount"],
        data["total"],
        data["method"],
        data.get("details", "")
    )

    notify_admin(order_id, message)
    states.pop(uid, None)

    bot.send_message(
        uid,
        "🖤 <b>ЗАЯВКА СОЗДАНА!</b>\n"
        f"{GOLD}\n"
        f"🆔 Номер заказа: <b>#{order_id}</b>\n\n"
        "Подтверждение отправлено администратору.\n"
        "После проверки оплаты заказ будет обработан.\n\n"
        "Спасибо, что выбрали @QoriionShopBot, приходите ещё!",
        parse_mode="HTML",
        reply_markup=main_menu()
    )

    return True


# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):
    uid = message.from_user.id

    states.pop(uid, None)
    register_user(message.from_user)

    bot.send_message(
        message.chat.id,
        welcome_text(),
        parse_mode="HTML",
        reply_markup=main_menu()
    )


# ==================================================
# CALLBACKS
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    uid = call.from_user.id
    data = states.get(uid, {})

    # Покупка Stars
    if call.data.startswith("stars_"):
        try:
            amount = int(call.data.split("_")[1])
        except ValueError:
            bot.answer_callback_query(call.id, "Ошибка")
            return

        price = STARS_PRICES.get(amount)

        if not price:
            bot.answer_callback_query(call.id, "Товар не найден")
            return

        bot.answer_callback_query(call.id)

        start_payment(uid, {
            "kind": "Покупка Stars",
            "description": f"{amount} Stars",
            "amount": amount,
            "total": price,
            "details": ""
        })
        return

    # Покупка Premium
    if call.data.startswith("premium_"):
        months = call.data.split("_")[1]

        period = {
            "3": "3 месяца",
            "6": "6 месяцев",
            "12": "12 месяцев"
        }.get(months)

        if not period:
            bot.answer_callback_query(call.id, "Тариф не найден")
            return

        bot.answer_callback_query(call.id)

        states[uid] = {
            "step": "premium_username",
            "kind": "Покупка Premium",
            "description": f"Premium на {period}",
            "amount": period,
            "total": PREMIUM_PRICES[period],
            "details": ""
        }

        bot.send_message(
            uid,
            "💎 <b>TELEGRAM PREMIUM</b>\n\n"
            "Напиши username получателя.\n"
            "Например: @username",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    # Отмена
    if call.data == "cancel":
        states.pop(uid, None)
        bot.answer_callback_query(call.id, "Отменено")

        bot.send_message(
            uid,
            "🖤 Заказ отменён.\nГлавное меню:",
            reply_markup=main_menu()
        )
        return

    # Оплата
    if call.data in ("pay_mono", "pay_ton"):
        if data.get("step") != "payment_method":
            bot.answer_callback_query(call.id, "Заявка не найдена")
            return

        method = (
            "Monobank"
            if call.data == "pay_mono"
            else "TON Wallet"
        )

        states[uid]["method"] = method
        states[uid]["step"] = "receipt"

        if method == "Monobank":
            details = (
                "💳 <b>MONOBANK</b>\n\n"
                f"Карта:\n<code>{html.escape(MONO_CARD or 'Не настроена')}</code>"
            )
        else:
            details = (
                "💎 <b>TON WALLET</b>\n\n"
                f"Кошелёк:\n<code>{html.escape(TON_WALLET or 'Не настроен')}</code>"
            )

        bot.answer_callback_query(call.id)

        bot.send_message(
            uid,
            "🖤 <b>РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ</b>\n"
            f"{GOLD}\n"
            f"{details}\n\n"
            f"💰 Сумма: <b>{data['total']:.2f} грн</b>\n\n"
            "После оплаты отправь скриншот квитанции "
            "или текст подтверждения.",
            parse_mode="HTML",
            reply_markup=back_keyboard()
        )
        return

    # Админские кнопки
    if call.data.startswith(("paid_", "reject_", "done_")):
        if uid != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа")
            return

        action, order_id_text = call.data.split("_", 1)

        try:
            order_id = int(order_id_text)
        except ValueError:
            bot.answer_callback_query(call.id, "Ошибка заказа")
            return

        order = get_order(order_id)

        if not order:
            bot.answer_callback_query(call.id, "Заказ не найден")
            return

        if order["status"] == "Выполнен":
            bot.answer_callback_query(call.id, "Заказ уже выполнен")
            return

        if action == "paid":
            update_order(order_id, "Оплата подтверждена")

            bot.send_message(
                order["user_id"],
                f"✅ Оплата заказа #{order_id} подтверждена!"
            )

            bot.answer_callback_query(
                call.id,
                "Оплата подтверждена"
            )

        elif action == "reject":
            update_order(order_id, "Отклонён")

            bot.send_message(
                order["user_id"],
                f"❌ Заказ #{order_id} отклонён.\n"
                f"Поддержка: {SUPPORT}"
            )

            bot.answer_callback_query(call.id, "Отклонено")

        elif action == "done":
            update_order(order_id, "Выполнен")

            completed, spent, stars = get_user_stats(order["user_id"])
            level = get_level(completed)

            bot.send_message(
                order["user_id"],
                f"🎉 <b>ЗАКАЗ #{order_id} ВЫПОЛНЕН!</b>\n\n"
                f"🏆 Твой текущий статус: <b>{level}</b>\n\n"
                "Спасибо за покупку!",
                parse_mode="HTML"
            )

            try:
                bot.send_message(
                    CHANNEL,
                    "🖤 <b>QORIIION SHOP</b>\n\n"
                    f"🎉 Заказ <b>#{order_id}</b> успешно выполнен!\n"
                    f"📦 {html.escape(order['description'])}\n\n"
                    "Спасибо, что выбрали @QoriionShopBot, приходите ещё!",
                    parse_mode="HTML"
                )
            except Exception:
                logging.exception("Ошибка публикации в канал")

            bot.answer_callback_query(call.id, "Заказ выполнен")

        try:
            bot.edit_message_reply_markup(
                call.message.chat.id,
                call.message.message_id,
                reply_markup=None
            )
        except Exception:
            pass

        return

    bot.answer_callback_query(call.id, "Неизвестная команда")


# ==================================================
# СООБЩЕНИЯ ПОЛЬЗОВАТЕЛЕЙ
# ==================================================

@bot.message_handler(content_types=["text", "photo"])
def messages(message):
    uid = message.from_user.id
    text = (message.text or "").strip()

    register_user(message.from_user)

    data = states.get(uid)

    # Обработка текущего шага
    if data:
        step = data.get("step")

        if step == "receipt":
            create_receipt_order(message)
            return

        # Покупка TON
        if step == "ton_buy_amount":
            try:
                amount = float(text.replace(",", "."))
                if amount <= 0 or amount > 100000:
                    raise ValueError
            except ValueError:
                bot.send_message(
                    uid,
                    "Введи количество TON от 0.01 до 100000."
                )
                return

            total = round(amount * TON_PRICE, 2)

            start_payment(uid, {
                "kind": "Покупка TON",
                "description": f"{amount:g} TON",
                "amount": amount,
                "total": total,
                "details": ""
            })
            return

        # Premium username
        if step == "premium_username":
            username = text.replace("@", "").strip()

            if not username or " " in username:
                bot.send_message(uid, "Введи корректный username.")
                return

            data["details"] = "@" + username
            start_payment(uid, data)
            return

        # Продажа TON
        if step == "sell_ton_amount":
            try:
                amount = float(text.replace(",", "."))
                if amount <= 0 or amount > 100000:
                    raise ValueError
            except ValueError:
                bot.send_message(uid, "Введи корректное количество TON.")
                return

            total = round(amount * TON_SELL_PRICE, 2)

            states[uid] = {
                "step": "sell_ton_method",
                "kind": "Продажа TON",
                "description": f"{amount:g} TON",
                "amount": amount,
                "total": total
            }

            kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
            kb.row("💳 На Monobank", "💎 На TON Wallet")
            kb.row("↩️ Назад")

            bot.send_message(
                uid,
                "🖤 <b>РАСЧЁТ ПРОДАЖИ TON</b>\n"
                f"{GOLD}\n"
                f"💠 Количество: <b>{amount:g} TON</b>\n"
                f"💰 Курс: <b>1 TON = {TON_SELL_PRIC

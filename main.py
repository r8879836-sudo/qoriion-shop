
import os
import re
import sqlite3
import logging
from decimal import Decimal, InvalidOperation
from datetime import datetime

import telebot
from telebot import types
from flask import Flask, request

# ==================================================
# НАСТРОЙКИ
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))

BOT_USERNAME = "QoriionShopBot"
SUPPORT = "@qoriion"
CHANNEL = "@Qoriion_Shop"

MONO_CARD = os.getenv("MONO_CARD", "")
PRIVAT_CARD = os.getenv("PRIVAT_CARD", "")
TON_WALLET = os.getenv("TON_WALLET", "")

TON_PRICE = Decimal(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = Decimal(os.getenv("TON_SELL_PRICE", "32"))
STAR_SELL_PRICE = Decimal(os.getenv("STAR_SELL_PRICE", "0.70"))

DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения Render")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("qoriion")

# ==================================================
# КАТАЛОГ
# ==================================================

STARS_PRICES = {
    50: 38,
    100: 77,
    150: 113,
    200: 150,
    500: 300,
    1000: 750,
    5000: 3570,
}

PREMIUM_PRICES = {
    "3 месяца": 659,
    "6 месяцев": 1100,
    "12 месяцев": 1800,
}

# Временные состояния пользователей
user_states = {}

# ==================================================
# БАЗА ДАННЫХ
# ==================================================

def db():
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0,
            completed_orders INTEGER DEFAULT 0,
            created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount REAL DEFAULT 0,
            price REAL DEFAULT 0,
            status TEXT,
            receipt_id TEXT,
            created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            amount REAL,
            recipient TEXT,
            status TEXT,
            created_at TEXT
        )
    """)

    conn.commit()
    conn.close()


def register_user(user):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        INSERT OR IGNORE INTO users
        (user_id, username, balance, completed_orders, created_at)
        VALUES (?, ?, 0, 0, ?)
    """, (
        user.id,
        user.username or "",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    cur.execute("""
        UPDATE users SET username = ? WHERE user_id = ?
    """, (user.username or "", user.id))

    conn.commit()
    conn.close()


def get_user(user_id):
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    result = cur.fetchone()
    conn.close()
    return result


def get_balance(user_id):
    user = get_user(user_id)
    return float(user["balance"]) if user else 0.0


def change_balance(user_id, amount):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        UPDATE users
        SET balance = balance + ?
        WHERE user_id = ?
    """, (float(amount), user_id))

    conn.commit()
    conn.close()


def add_completed_order(user_id):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        UPDATE users
        SET completed_orders = completed_orders + 1
        WHERE user_id = ?
    """, (user_id,))

    conn.commit()
    conn.close()


def create_order(user_id, username, product, amount, price):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, price, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        username or "",
        product,
        float(amount),
        float(price),
        "Ожидает оплаты",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    order_id = cur.lastrowid
    conn.commit()
    conn.close()
    return order_id


def get_order(order_id):
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    result = cur.fetchone()
    conn.close()
    return result


def update_order(order_id, status, receipt_id=None):
    conn = db()
    cur = conn.cursor()

    if receipt_id is not None:
        cur.execute("""
            UPDATE orders
            SET status = ?, receipt_id = ?
            WHERE id = ?
        """, (status, receipt_id, order_id))
    else:
        cur.execute("""
            UPDATE orders SET status = ? WHERE id = ?
        """, (status, order_id))

    conn.commit()
    conn.close()


def create_withdrawal(user_id, username, amount, recipient):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO withdrawals
        (user_id, username, amount, recipient, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        user_id,
        username or "",
        float(amount),
        recipient,
        "Ожидает отправки",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))

    withdrawal_id = cur.lastrowid
    conn.commit()
    conn.close()
    return withdrawal_id


def get_withdrawal(withdrawal_id):
    conn = db()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM withdrawals WHERE id = ?",
        (withdrawal_id,)
    )
    result = cur.fetchone()
    conn.close()
    return result


def update_withdrawal(withdrawal_id, status):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        UPDATE withdrawals SET status = ? WHERE id = ?
    """, (status, withdrawal_id))

    conn.commit()
    conn.close()


# ==================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==================================================

def money(value):
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def username_text(user):
    if user.username:
        return f"@{user.username}"
    return f"<code>{user.id}</code>"


def get_level(completed):
    if completed >= 25:
        return "💎 Premium VIP"
    if completed >= 10:
        return "👑 VIP клиент"
    if completed >= 5:
        return "⭐ Постоянный клиент"
    if completed >= 1:
        return "🛍 Клиент"
    return "🌱 Новичок"


def set_state(user_id, state, data=None):
    user_states[user_id] = {
        "state": state,
        "data": data or {}
    }


def get_state(user_id):
    return user_states.get(user_id, {})


def clear_state(user_id):
    user_states.pop(user_id, None)


def main_menu():
    kb = types.InlineKeyboardMarkup(row_width=3)

    items = [
        ("⭐ Купить Stars", "buy_stars"),
        ("💎 Купить TON", "buy_ton"),
        ("🎁 Premium", "premium"),
        ("📤 Продать Stars", "sell_stars"),
        ("📥 Продать TON", "sell_ton"),
        ("🖼 NFT", "nft"),
        ("👤 Профиль", "profile"),
        ("📦 Мои покупки", "my_orders"),
        ("⭐ Отзывы", "reviews"),
        ("🆘 Поддержка", "support"),
    ]

    for i in range(0, len(items), 3):
        row = [
            types.InlineKeyboardButton(
                title,
                callback_data=callback
            )
            for title, callback in items[i:i + 3]
        ]
        kb.row(*row)

    return kb


def back_button():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад в меню",
        callback_data="back_menu"
    ))
    return kb


def payment_keyboard(order_id):
    kb = types.InlineKeyboardMarkup(row_width=1)

    kb.add(types.InlineKeyboardButton(
        "🏦 Monobank",
        callback_data=f"pay_mono_{order_id}"
    ))

    kb.add(types.InlineKeyboardButton(
        "💳 PrivatBank",
        callback_data=f"pay_privat_{order_id}"
    ))

    kb.add(types.InlineKeyboardButton(
        "💎 TON Wallet",
        callback_data=f"pay_ton_{order_id}"
    ))

    kb.add(types.InlineKeyboardButton(
        "⬅️ Отмена",
        callback_data="back_menu"
    ))

    return kb


def admin_order_keyboard(order_id):
    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "✅ Подтвердить",
            callback_data=f"approve_{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"reject_{order_id}"
        )
    )

    return kb


def admin_withdraw_keyboard(withdrawal_id):
    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "✅ Выполнено",
            callback_data=f"wdone_{withdrawal_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"wreject_{withdrawal_id}"
        )
    )

    return kb


def send_admin(text, reply_markup=None):
    try:
        bot.send_message(
            ADMIN_ID,
            text,
            reply_markup=reply_markup
        )
    except Exception:
        logger.exception("Не удалось отправить сообщение администратору")


def show_menu(chat_id, user):
    text = (
        "👋 <b>Добро пожаловать в Qoriion Shop!</b>\n\n"
        "🛍 Здесь ты можешь купить и продать Telegram Stars, "
        "TON и оформить Premium.\n\n"
        "💎 <b>Выбирай нужный раздел ниже:</b>"
    )

    bot.send_message(
        chat_id,
        text,
        reply_markup=main_menu()
    )


def show_stars_catalog(chat_id):
    text = "⭐ <b>ПРАЙС НА TELEGRAM STARS</b>\n\n"

    for amount, price in STARS_PRICES.items():
        text += f"⭐ {amount} Stars — <b>{price} грн</b>\n"

    text += (
        "\n✏️ Можно указать своё количество.\n"
        "Минимальный заказ — 50 Stars."
    )

    kb = types.InlineKeyboardMarkup(row_width=2)

    for amount in STARS_PRICES:
        kb.add(types.InlineKeyboardButton(
            f"{amount} Stars",
            callback_data=f"stars_{amount}"
        ))

    kb.add(types.InlineKeyboardButton(
        "✏️ Свое количество",
        callback_data="stars_custom"
    ))

    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад",
        callback_data="back_menu"
    ))

    bot.send_message(chat_id, text, reply_markup=kb)


def show_premium_catalog(chat_id):
    text = "🎁 <b>TELEGRAM PREMIUM</b>\n\n"

    for period, price in PREMIUM_PRICES.items():
        text += f"💎 {period} — <b>{price} грн</b>\n"

    kb = types.InlineKeyboardMarkup(row_width=1)

    for period, price in PREMIUM_PRICES.items():
        key = period.split()[0]
        kb.add(types.InlineKeyboardButton(
            f"{period} — {price} грн",
            callback_data=f"premium_{key}"
        ))

    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад",
        callback_data="back_menu"
    ))

    bot.send_message(chat_id, text, reply_markup=kb)


def show_profile(chat_id, user):
    data = get_user(user.id)
    balance = float(data["balance"])
    completed = int(data["completed_orders"])
    level = get_level(completed)

    text = (
        "👤 <b>ТВОЙ ПРОФИЛЬ</b>\n\n"
        f"🆔 ID: <code>{user.id}</code>\n"
        f"👤 Имя: {user.first_name or 'Пользователь'}\n"
        f"⭐ Статус: <b>{level}</b>\n"
        f"📦 Выполнено заказов: <b>{completed}</b>\n\n"
        f"💰 Баланс: <b>{money(balance)} Stars</b>\n\n"
        "Здесь ты можешь вывести Stars, "
        "которые были начислены после проверки оплаты."
    )

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton(
        "📤 Вывести Stars",
        callback_data="withdraw"
    ))
    kb.add(types.InlineKeyboardButton(
        "⬅️ Назад",
        callback_data="back_menu"
    ))

    bot.send_message(chat_id, text, reply_markup=kb)


def start_payment(chat_id, user, product, amount, price):
    order_id = create_order(
        user.id,
        user.username,
        product,
        amount,
        price
    )

    text = (
        f"🛒 <b>ЗАКАЗ №{order_id}</b>\n\n"
        f"📦 Товар: <b>{product}</b>\n"
        f"💰 К оплате: <b>{money(price)} грн</b>\n\n"
        "Выбери способ оплаты:"
    )

    bot.send_message(
        chat_id,
        text,
        reply_markup=payment_keyboard(order_id)
    )


def ask_receipt(chat_id, order_id, method):
    order = get_order(order_id)

    if not order:
        bot.send_message(chat_id, "❌ Заказ не найден.")
        return

    update_order(order_id, f"Ожидает квитанцию: {method}")

    if method == "Monobank":
        payment = MONO_CARD or "Реквизиты уточняйте у поддержки"
    elif method == "PrivatBank":
        payment = PRIVAT_CARD or "Реквизиты уточняйте у поддержки"
    else:
        payment = TON_WALLET or "TON-кошелёк уточняйте у поддержки"

    text = (
        f"💳 <b>ОПЛАТА ЗАКАЗА №{order_id}</b>\n\n"
        f"Способ: <b>{method}</b>\n"
        f"Сумма: <b>{money(order['price'])} грн</b>\n\n"
        f"Реквизиты:\n<code>{payment}</code>\n\n"
        "После оплаты отправь сюда фото или скриншот квитанции."
    )

    bot.send_message(chat_id, text)
    set_state(
        chat_id,
        "waiting_receipt",
        {"order_id": order_id}
)
  # ==================================================
# СОЗДАНИЕ ЗАКАЗОВ НА ПОКУПКУ
# ==================================================

def create_stars_order(chat_id, user, amount):
    if amount < 50:
        bot.send_message(
            chat_id,
            "❌ Минимальный заказ — 50 Stars."
        )
        return

    if amount in STARS_PRICES:
        price = STARS_PRICES[amount]
    else:
        # Для нестандартного количества используем ближайшую
        # цену за одну звезду из каталога 100 Stars.
        price = round(amount * (STARS_PRICES[100] / 100), 2)

    start_payment(
        chat_id,
        user,
        f"Telegram Stars — {amount}",
        amount,
        price
    )


def create_ton_order(chat_id, user, amount):
    if amount <= 0:
        bot.send_message(chat_id, "❌ Введи корректное количество TON.")
        return

    price = amount * TON_PRICE

    start_payment(
        chat_id,
        user,
        f"TON — {money(amount)}",
        amount,
        price
    )


def create_premium_order(chat_id, user, period):
    price = PREMIUM_PRICES.get(period)

    if not price:
        bot.send_message(chat_id, "❌ Такой тариф не найден.")
        return

    start_payment(
        chat_id,
        user,
        f"Telegram Premium — {period}",
        1,
        price
    )


# ==================================================
# ОТПРАВКА КВИТАНЦИИ
# ==================================================

def send_receipt_confirmation(chat_id, order_id):
    kb = types.InlineKeyboardMarkup(row_width=2)

    kb.add(
        types.InlineKeyboardButton(
            "✅ Так",
            callback_data=f"proofyes_{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Нет",
            callback_data=f"proofno_{order_id}"
        )
    )

    bot.send_message(
        chat_id,
        "Проверь квитанцию. Она верная?",
        reply_markup=kb
    )


def send_receipt_to_admin(order_id):
    order = get_order(order_id)

    if not order:
        return

    text = (
        f"🧾 <b>НОВАЯ КВИТАНЦИЯ</b>\n\n"
        f"Заказ: <b>#{order_id}</b>\n"
        f"Пользователь: <code>{order['user_id']}</code>\n"
        f"Username: @{order['username'] or 'нет'}\n"
        f"Товар: <b>{order['product']}</b>\n"
        f"Сумма: <b>{money(order['price'])} грн</b>\n"
        f"Статус: <b>{order['status']}</b>"
    )

    send_admin(
        text,
        admin_order_keyboard(order_id)
    )


# ==================================================
# ВЫВОД STARS
# ==================================================

def begin_withdrawal(chat_id, user):
    balance = get_balance(user.id)

    if balance <= 0:
        bot.send_message(
            chat_id,
            "❌ На твоём балансе пока нет Stars.\n\n"
            "Stars начисляются после проверки квитанции администратором."
        )
        return

    set_state(user.id, "withdraw_type")

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton(
            "👤 Себе",
            callback_data="wtype_self"
        ),
        types.InlineKeyboardButton(
            "👥 Другу",
            callback_data="wtype_friend"
        ),
        types.InlineKeyboardButton(
            "⬅️ Отмена",
            callback_data="back_menu"
        )
    )

    bot.send_message(
        chat_id,
        f"📤 <b>ВЫВОД STARS</b>\n\n"
        f"Твой баланс: <b>{money(balance)} Stars</b>\n\n"
        "Кому отправляем Stars?",
        reply_markup=kb
    )


def ask_withdraw_amount(chat_id, user):
    set_state(user.id, "withdraw_amount")

    bot.send_message(
        chat_id,
        "⭐ Введи количество Stars для вывода.\n\n"
        "Количество не должно превышать твой баланс."
    )


def ask_withdraw_recipient(chat_id, user, amount):
    set_state(
        user.id,
        "withdraw_recipient",
        {"amount": amount}
    )

    bot.send_message(
        chat_id,
        "👤 Отправь username получателя в формате @username.\n\n"
        "Если выводишь себе, отправь свой username."
    )


def create_withdraw_request(chat_id, user, amount, recipient):
    balance = get_balance(user.id)

    if amount <= 0:
        bot.send_message(chat_id, "❌ Некорректное количество.")
        return

    if amount > balance:
        bot.send_message(
            chat_id,
            "❌ Недостаточно Stars на балансе."
        )
        return

    # Резервируем баланс сразу при создании заявки.
    change_balance(user.id, -amount)

    withdrawal_id = create_withdrawal(
        user.id,
        user.username,
        amount,
        recipient
    )

    clear_state(user.id)

    bot.send_message(
        chat_id,
        f"✅ <b>Заявка на вывод №{withdrawal_id} создана!</b>\n\n"
        f"⭐ Количество: <b>{money(amount)} Stars</b>\n"
        f"👤 Получатель: <b>{recipient}</b>\n\n"
        "Администратор проверит заявку и отправит Stars вручную через Fragment.\n"
        "После отправки статус заявки будет изменён."
    )

    admin_text = (
        f"📤 <b>НОВАЯ ЗАЯВКА НА ВЫВОД</b>\n\n"
        f"Заявка: <b>#{withdrawal_id}</b>\n"
        f"Пользователь: <code>{user.id}</code>\n"
        f"Username: @{user.username or 'нет'}\n"
        f"Количество: <b>{money(amount)} Stars</b>\n"
        f"Получатель: <b>{recipient}</b>\n\n"
        "Отправь Stars через Fragment, затем нажми «Выполнено»."
    )

    send_admin(
        admin_text,
        admin_withdraw_keyboard(withdrawal_id)
    )


# ==================================================
# ПРОДАЖА STARS И TON
# ==================================================

def begin_sell_stars(chat_id, user):
    set_state(user.id, "sell_stars_amount")

    bot.send_message(
        chat_id,
        f"⭐ <b>ПРОДАЖА STARS</b>\n\n"
        f"Наш курс: <b>{money(STAR_SELL_PRICE)} грн за 1 Star</b>\n\n"
        "Введи количество Stars, которое хочешь продать."
    )


def begin_sell_ton(chat_id, user):
    set_state(user.id, "sell_ton_amount")

    bot.send_message(
        chat_id,
        f"💎 <b>ПРОДАЖА TON</b>\n\n"
        f"Наш курс: <b>{money(TON_SELL_PRICE)} грн за 1 TON</b>\n\n"
        "Введи количество TON, которое хочешь продать."
    )


def create_sell_request(user, product, amount, price):
    text = (
        f"📥 <b>НОВАЯ ЗАЯВКА НА ПРОДАЖУ</b>\n\n"
        f"Пользователь: <code>{user.id}</code>\n"
        f"Username: @{user.username or 'нет'}\n"
        f"Товар: <b>{product}</b>\n"
        f"Количество: <b>{money(amount)}</b>\n"
        f"Расчётная сумма: <b>{money(price)} грн</b>\n\n"
        "Свяжись с пользователем для завершения сделки."
    )

    send_admin(text)

    bot.send_message(
        user.id,
        "✅ Заявка отправлена администратору!\n\n"
        "С тобой свяжутся для согласования сделки."
    )


# ==================================================
# МОИ ПОКУПКИ
# ==================================================

def show_my_orders(chat_id, user):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        SELECT * FROM orders
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 10
    """, (user.id,))

    orders = cur.fetchall()
    conn.close()

    if not orders:
        bot.send_message(
            chat_id,
            "📦 У тебя пока нет заказов.",
            reply_markup=back_button()
        )
        return

    text = "📦 <b>ТВОИ ПОСЛЕДНИЕ ЗАКАЗЫ</b>\n\n"

    for order in orders:
        text += (
            f"🧾 Заказ <b>#{order['id']}</b>\n"
            f"Товар: {order['product']}\n"
            f"Сумма: {money(order['price'])} грн\n"
            f"Статус: <b>{order['status']}</b>\n"
            f"Дата: {order['created_at']}\n\n"
        )

    bot.send_message(
        chat_id,
        text,
        reply_markup=back_button()
    )


# ==================================================
# АДМИНИСТРАТИВНЫЕ ФУНКЦИИ
# ==================================================

def approve_order(order_id):
    order = get_order(order_id)

    if not order:
        return False, "Заказ не найден."

    if order["status"] == "Выполнен":
        return False, "Этот заказ уже подтверждён."

    update_order(order_id, "Выполнен")

    # При покупке Stars зачисляем Stars на баланс пользователя
    if str(order["product"]).startswith("Telegram Stars"):
        change_balance(order["user_id"], order["amount"])

    add_completed_order(order["user_id"])

    try:
        bot.send_message(
            order["user_id"],
            f"🎉 <b>Оплата заказа #{order_id} подтверждена!</b>\n\n"
            f"📦 Товар: <b>{order['product']}</b>\n\n"
            "Если это покупка Stars, они уже зачислены на твой баланс бота.\n"
            "Перейди в профиль, чтобы оформить вывод."
        )
    except Exception:
        logger.exception("Не удалось уведомить пользователя")

    return True, "Заказ подтверждён."


def reject_order(order_id):
    order = get_order(order_id)

    if not order:
        return False, "Заказ не найден."

    if order["status"] == "Выполнен":
        return False, "Нельзя отклонить уже выполненный заказ."

    update_order(order_id, "Отклонён")

    try:
        bot.send_message(
            order["user_id"],
            f"❌ <b>Заказ #{order_id} отклонён.</b>\n\n"
            "Если считаешь, что произошла ошибка, напиши в поддержку: "
            f"{SUPPORT}"
        )
    except Exception:
        logger.exception("Не удалось уведомить пользователя")

    return True, "Заказ отклонён."


def complete_withdrawal(withdrawal_id):
    withdrawal = get_withdrawal(withdrawal_id)

    if not withdrawal:
        return False, "Заявка не найдена."

    if withdrawal["status"] != "Ожидает отправки":
        return False, "Заявка уже обработана."

    update_withdrawal(withdrawal_id, "Выполнено")

    try:
        bot.send_message(
            withdrawal["user_id"],
            f"✅ <b>Вывод #{withdrawal_id} выполнен!</b>\n\n"
            f"⭐ Отправлено: <b>{money(withdrawal['amount'])} Stars</b>\n"
            f"👤 Получатель: <b>{withdrawal['recipient']}</b>"
        )
    except Exception:
        logger.exception("Не удалось уведомить пользователя")

    return True, "Вывод отмечен как выполненный."


def reject_withdrawal(withdrawal_id):
    withdrawal = get_withdrawal(withdrawal_id)

    if not withdrawal:
        return False, "Заявка не найдена."

    if withdrawal["status"] != "Ожидает отправки":
        return False, "Заявка уже обработана."

    update_withdrawal(withdrawal_id, "Отклонено")

    # Возвращаем зарезервированные Stars пользователю.
    change_balance(
        withdrawal["user_id"],
        withdrawal["amount"]
    )

    try:
        bot.send_message(
            withdrawal["user_id"],
            f"❌ <b>Заявка на вывод #{withdrawal_id} отклонена.</b>\n\n"
            f"⭐ {money(withdrawal['amount'])} Stars возвращены на баланс."
        )
    except Exception:
        logger.exception("Не удалось уведомить пользователя")
 return True, "Заявка отклонена, баланс возвращён."

# ==================================================
# КОМАНДА /START
# ==================================================

@bot.message_handler(commands=["start"])
def start_command(message):
    register_user(message.from_user)
    clear_state(message.from_user.id)
    show_menu(message.chat.id, message.from_user)


# ==================================================
# АДМИН-ПАНЕЛЬ
# ==================================================

@bot.message_handler(commands=["admin"])
def admin_command(message):
    if message.from_user.id != ADMIN_ID:
        return

    kb = types.InlineKeyboardMarkup(row_width=1)

    kb.add(
        types.InlineKeyboardButton(
            "📦 Последние заказы",
            callback_data="admin_orders"
        ),
        types.InlineKeyboardButton(
            "👥 Статистика",
            callback_data="admin_stats"
        ),
        types.InlineKeyboardButton(
            "💰 Изменить баланс",
            callback_data="admin_balance"
        )
    )

    bot.send_message(
        message.chat.id,
        "⚙️ <b>АДМИН-ПАНЕЛЬ QORIION SHOP</b>",
        reply_markup=kb
    )


def show_admin_orders(chat_id):
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        SELECT * FROM orders
        ORDER BY id DESC
        LIMIT 15
    """)

    orders = cur.fetchall()
    conn.close()

    if not orders:
        bot.send_message(chat_id, "Заказов пока нет.")
        return

    for order in orders:
        text = (
            f"📦 <b>Заказ #{order['id']}</b>\n\n"
            f"Пользователь: <code>{order['user_id']}</code>\n"
            f"Товар: {order['product']}\n"
            f"Сумма: {money(order['price'])} грн\n"
            f"Статус: <b>{order['status']}</b>"
        )

        if order["status"] not in ("Выполнен", "Отклонён"):
            bot.send_message(
                chat_id,
                text,
                reply_markup=admin_order_keyboard(order["id"])
            )
        else:
            bot.send_message(chat_id, text)


def show_admin_stats(chat_id):
    conn = db()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM users")
    users_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM orders")
    orders_count = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM orders WHERE status = 'Выполнен'
    """)
    completed = cur.fetchone()[0]

    cur.execute("""
        SELECT COALESCE(SUM(price), 0)
        FROM orders WHERE status = 'Выполнен'
    """)
    revenue = cur.fetchone()[0]

    conn.close()

    bot.send_message(
        chat_id,
        "📊 <b>СТАТИСТИКА МАГАЗИНА</b>\n\n"
        f"👥 Пользователей: <b>{users_count}</b>\n"
        f"📦 Всего заказов: <b>{orders_count}</b>\n"
        f"✅ Выполнено заказов: <b>{completed}</b>\n"
        f"💰 Сумма выполненных заказов: <b>{money(revenue)} грн</b>"
    )


# ==================================================
# ОБРАБОТЧИКИ КНОПОК
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    user = call.from_user
    user_id = user.id
    data = call.data
    chat_id = call.message.chat.id

    try:
        bot.answer_callback_query(call.id)
    except Exception:
        pass

    # ----------------------------
    # НАЗАД В МЕНЮ
    # ----------------------------

    if data == "back_menu":
        clear_state(user_id)
        show_menu(chat_id, user)
        return

    # ----------------------------
    # ПОКУПКА STARS
    # ----------------------------

    if data == "buy_stars":
        show_stars_catalog(chat_id)
        return

    if data.startswith("stars_"):
        value = data.replace("stars_", "")

        if value == "custom":
            set_state(user_id, "custom_stars")
            bot.send_message(
                chat_id,
                "✏️ Введи количество Stars.\n"
                "Минимум — 50."
            )
            return

        try:
            amount = int(value)
        except ValueError:
            return

        create_stars_order(chat_id, user, amount)
        return

    # ----------------------------
    # PREMIUM
    # ----------------------------

    if data == "premium":
        show_premium_catalog(chat_id)
        return

    if data.startswith("premium_"):
        key = data.replace("premium_", "")
        period = f"{key} месяцев"

        create_premium_order(chat_id, user, period)
        return

    # ----------------------------
    # ПОКУПКА TON
    # ----------------------------

    if data == "buy_ton":
        set_state(user_id, "buy_ton_amount")

        bot.send_message(
            chat_id,
            f"💎 <b>ПОКУПКА TON</b>\n\n"
            f"Курс: <b>1 TON = {money(TON_PRICE)} грн</b>\n\n"
            "Введи количество TON, которое хочешь купить."
        )
        return

    # ----------------------------
    # ОПЛАТА
    # ----------------------------

    if data.startswith("pay_mono_"):
        order_id = int(data.split("_")[-1])
        ask_receipt(chat_id, order_id, "Monobank")
        return

    if data.startswith("pay_privat_"):
        order_id = int(data.split("_")[-1])
        ask_receipt(chat_id, order_id, "PrivatBank")
        return

    if data.startswith("pay_ton_"):
        order_id = int(data.split("_")[-1])
        ask_receipt(chat_id, order_id, "TON Wallet")
        return

    # ----------------------------
    # ПОДТВЕРЖДЕНИЕ КВИТАНЦИИ
    # ----------------------------

    if data.startswith("proofyes_"):
        order_id = int(data.split("_")[-1])
        order = get_order(order_id)

        if not order or order["user_id"] != user_id:
            bot.send_message(chat_id, "❌ Заказ не найден.")
            return

        if not order["receipt_id"]:
            bot.send_message(
                chat_id,
                "❌ Сначала отправь квитанцию."
            )
            return

        update_order(order_id, "Ожидает проверки")

        bot.send_message(
            chat_id,
            "😄Окей! Зараз наші співробітники перевірять ваш чек / квитанцію✔️\n\n"
            "⏱ Зазвичай це займає від 15 до 180 хвилин\n\n"
            "⚠️ Ми перевіряємо чеки у робочий час — з 08:00 до 00:00 за Києвом 🇺🇦\n\n"
            "Якщо все буде добре, зірки зарахуються на баланс бота, "
            "після чого ви зможете їх вивести."
        )

        send_receipt_to_admin(order_id)
        return

    if data.startswith("proofno_"):
        order_id = int(data.split("_")[-1])
        order = get_order(order_id)

        if not order or order["user_id"] != user_id:
            bot.send_message(chat_id, "❌ Заказ не найден.")
            return

        update_order(order_id, "Ожидает квитанцию")
        set_state(
            user_id,
            "waiting_receipt",
            {"order_id": order_id}
        )

        bot.send_message(
            chat_id,
            "Отправь правильную квитанцию ещё раз."
        )
        return

    # ----------------------------
    # ПРОФИЛЬ И ВЫВОД
    # ----------------------------

    if data == "profile":
        show_profile(chat_id, user)
        return

    if data == "withdraw":
        begin_withdrawal(chat_id, user)
        return

    if data == "wtype_self":
        ask_withdraw_amount(chat_id, user)
        set_state(user_id, "withdraw_amount", {"recipient_type": "self"})
        return

    if data == "wtype_friend":
        ask_withdraw_amount(chat_id, user)
        set_state(user_id, "withdraw_amount", {"recipient_type": "friend"})
        return

    # ----------------------------
    # ПРОДАЖА STARS / TON
    # ----------------------------

    if data == "sell_stars":
        begin_sell_stars(chat_id, user)
        return

    if data == "sell_ton":
        begin_sell_ton(chat_id, user)
        return

    # ----------------------------
    # МОИ ПОКУПКИ
    # ----------------------------

    if data == "my_orders":
        show_my_orders(chat_id, user)
        return

    # ----------------------------
    # ОТЗЫВЫ И ПОДДЕРЖКА
    # ----------------------------

    if data == "reviews":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(
            "⭐ Открыть отзывы",
            url="https://t.me/Qoriion_Shop"
        ))

        bot.send_message(
            chat_id,
            "⭐ <b>ОТЗЫВЫ НАШИХ КЛИЕНТОВ</b>",
            reply_markup=kb
        )
        return

    if data == "support":
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(
            "🆘 Написать в поддержку",
            url="https://t.me/qoriion"
        ))

        bot.send_message(
            chat_id,
            "Если возникли вопросы, напиши нашей поддержке.",
            reply_markup=kb
        )
        return

    if data == "nft":
        bot.send_message(
            chat_id,
            "🖼 <b>NFT</b>\n\n"
            "По вопросам покупки и продажи NFT напиши в поддержку.",
            reply_markup=back_button()
        )
        return

    # ----------------------------
    # АДМИНСКИЕ КНОПКИ
    # ----------------------------

    if user_id == ADMIN_ID:

        if data == "admin_orders":
            show_admin_orders(chat_id)
            return

        if data == "admin_stats":
            show_admin_stats(chat_id)
            return

        if data.startswith("approve_"):
            order_id = int(data.split("_")[-1])
            success, message = approve_order(order_id)

            bot.send_message(
                chat_id,
                ("✅ " if success else "⚠️ ") + message
            )
            return

        if data.startswith("reject_"):
            order_id = int(data.split("_")[-1])
            success, message = reject_order(order_id)

            bot.send_message(
                chat_id,
                ("✅ " if success else "⚠️ ") + message
            )
            return

        if data.startswith("wdone_"):
            withdrawal_id = int(data.split("_")[-1])
            success, message = complete_withdrawal(withdrawal_id)

            bot.send_message(
                chat_id,
                ("✅ " if success else "⚠️ ") + message
            )
            return

        if data.startswith("wreject_"):
            withdrawal_id = int(data.split("_")[-1])
            success, message = reject_withdrawal(withdrawal_id)

            bot.send_message(
                chat_id,
                ("✅ " if success else "⚠️ ") + message
            )
            return


# ==================================================
# ПРИЁМ ТЕКСТОВЫХ СООБЩЕНИЙ
# ==================================================

@bot.message_handler(
    content_types=["text"],
    func=lambda message: not message.text.startswith("/")
)
def text_handler(message):
    user = message.from_user
    user_id = user.id
    chat_id = message.chat.id
    text = message.text.strip()

    state_data = get_state(user_id)
    state = state_data.get("state")
    data = state_data.get("data", {})

    if not state:
        return

    # ----------------------------
    # СВОЁ КОЛИЧЕСТВО STARS
    # ----------------------------

    if state == "custom_stars":
        try:
            amount = int(text)
        except ValueError:
            bot.send_message(chat_id, "❌ Введи целое число.")
            return

        if amount < 50:
            bot.send_message(
                chat_id,
                "❌ Минимальное количество — 50 Stars."
            )
            return

        clear_state(user_id)
        create_stars_order(chat_id, user, amount)
        return

    # ----------------------------
    # КОЛИЧЕСТВО TON ДЛЯ ПОКУПКИ
    # ----------------------------

    if state == "buy_ton_amount":
        try:
            amount = Decimal(text.replace(",", "."))
        except InvalidOperation:
            bot.send_message(
                chat_id,
                "❌ Введи число, например 2 или 0.5."
            )
            return

        if amount <= 0:
            bot.send_message(chat_id, "❌ Количество должно быть больше нуля.")
            return

        clear_state(user_id)
        create_ton_order(chat_id, user, float(amount))
        return

    # ----------------------------
    # КОЛИЧЕСТВО STARS ДЛЯ ПРОДАЖИ
    # ----------------------------

    if state == "sell_stars_amount":
        try:
            amount = Decimal(text.replace(",", "."))
        except InvalidOperation:
            bot.send_message(chat_id, "❌ Введи корректное число.")
            return

        if amount <= 0:
            bot.send_message(chat_id, "❌ Количество должно быть больше нуля.")
            return

        price = amount * STAR_SELL_PRICE

        clear_state(user_id)

        create_sell_request(
            user,
            "Stars",
            float(amount),
            float(price)
        )
        return

    # ----------------------------
    # КОЛИЧЕСТВО TON ДЛЯ ПРОДАЖИ
    # ----------------------------

    if state == "sell_ton_amount":
        try:
            amount = Decimal(text.replace(",", "."))
        except InvalidOperation:
            bot.send_message(chat_id, "❌ Введи корректное число.")
            return

        if amount <= 0:
            bot.send_message(chat_id, "❌ Количество должно быть больше нуля.")
            return

        price = amount * TON_SELL_PRICE

        clear_state(user_id)

        create_sell_request(
            user,
            "TON",
            float(amount),
            float(price)
        )
        return

    # ----------------------------
    # КОЛИЧЕСТВО STARS ДЛЯ ВЫВОДА
    # ----------------------------

    if state == "withdraw_amount":
        try:
            amount = Decimal(text.replace(",", "."))
        except InvalidOperation:
            bot.send_message(chat_id, "❌ Введи корректное число.")
            return

        if amount <= 0:
            bot.send_message(chat_id, "❌ Количество должно быть больше нуля.")
            return

        if amount > Decimal(str(get_balance(user_id))):
            bot.send_message(
                chat_id,
                "❌ На балансе недостаточно Stars."
            )
            return

        recipient_type = data.get("recipient_type", "self")

        if recipient_type == "self":
            recipient = f"@{user.username}" if user.username else str(user.id)

            clear_state(user_id)

            create_withdraw_request(
                chat_id,
                user,
                float(amount),
                recipient
            )
        else:
            ask_withdraw_recipient(
                chat_id,
                user,
                float(amount)
            )

        return

    # ----------------------------
    # ПОЛУЧАТЕЛЬ STARS
    # ----------------------------

    if state == "withdraw_recipient":
        if not re.fullmatch(r"@[A-Za-z0-9_]{5,32}", text):
            bot.send_message(
                chat_id,
                "❌ Введи корректный Telegram username, например @username."
            )
            return

        amount = data.get("amount")

        if not amount:
            clear_state(user_id)
            bot.send_message(chat_id, "❌ Ошибка заявки. Начни вывод заново.")
            return

        if amount > get_balance(user_id):
            clear_state(user_id)
            bot.send_message(
                chat_id,
                "❌ На балансе недостаточно Stars."
            )
            return

        create_withdraw_request(
            chat_id,
            user,
            float(amount),
            text
        )
        return


# ==================================================
# ПРИЁМ ФОТО КВИТАНЦИИ
# ==================================================

@bot.message_handler(content_types=["photo"])
def photo_handler(message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    state_data = get_state(user_id)

    if state_data.get("state") != "waiting_receipt":
        return

    order_id = state_data.get("data", {}).get("order_id")

    if not order_id:
        clear_state(user_id)
        bot.send_message(chat_id, "❌ Заказ не найден. Начни заново.")
        return

    order = get_order(order_id)

    if not order or order["user_id"] != user_id:
        clear_state(user_id)
        bot.send_message(chat_id, "❌ Заказ не найден.")
        return

    if order["status"] == "Выполнен":
        clear_state(user_id)
        bot.send_message(chat_id, "Этот заказ уже выполнен.")
        return

    file_id = message.photo[-1].file_id

    update_order(
        order_id,
        "Квитанция отправлена",
        file_id
    )

    clear_state(user_id)

    send_receipt_confirmation(chat_id, order_id)


# ==================================================
# ПРИЁМ ДОКУМЕНТА С КВИТАНЦИЕЙ
# ==================================================

@bot.message_handler(content_types=["document"])
def document_handler(message):
    user_id = message.from_user.id
    chat_id = message.chat.id

    state_data = get_state(user_id)

    if state_data.get("state") != "waiting_receipt":
        return

    order_id = state_data.get("data", {}).get("order_id")

    if not order_id:
        clear_state(user_id)
        bot.send_message(chat_id, "❌ Заказ не найден.")
        return

    order = get_order(order_id)

    if not order or order["user_id"] != user_id:
        clear_state(user_id)
        bot.send_message(chat_id, "❌ Заказ не найден.")
        return

    file_id = message.document.file_id

    update_order(
        order_id,
        "Квитанция отправлена",
        file_id
    )

    clear_state(user_id)

    send_receipt_confirmation(chat_id, order_id)


# ==================================================
# ОБРАБОТКА ОШИБОК
# ==================================================

@bot.message_handler(content_types=["sticker", "voice", "video", "audio"])
def unsupported_message(message):
    state_data = get_state(message.from_user.id)

    if state_data.get("state") == "waiting_receipt":
        bot.send_message(
            message.chat.id,
            "Отправь квитанцию фотографией или документом."
        )


# ==================================================
# FLASK / RENDER WEBHOOK
# ==================================================

@app.route("/", methods=["GET"])
def index():
    return "Qoriion Shop 2.0 is running!", 200


@app.route("/health", methods=["GET"])
def health():
    return {
        "status": "ok",
        "bot": "Qoriion Shop 2.0"
    }, 200


@app.route("/webhook", methods=["POST"])
def webhook():
    if request.headers.get("content-type") == "application/json":
        json_string = request.get_data().decode("utf-8")

        try:
            update = telebot.types.Update.de_json(json_string)
            bot.process_new_updates([update])
        except Exception:
            logger.exception("Ошибка обработки webhook")

        return "OK", 200

    return "Invalid content type", 400


# ==================================================
# ЗАПУСК
# ==================================================

init_db()

WEBHOOK_URL = os.getenv(
    "RENDER_EXTERNAL_URL",
    "https://qoriion-shop.onrender.com"
).rstrip("/")

try:
    bot.remove_webhook()
    bot.set_webhook(url=f"{WEBHOOK_URL}/webhook")
    logger.info("Webhook установлен: %s/webhook", WEBHOOK_URL)
except Exception:
    logger.exception("Не удалось установить webhook")


if __name__ == "__main__":
    port = int(os.getenv("PORT", "10000"))

    app.run(
        host="0.0.0.0",
        port=port
)

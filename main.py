
import os
import sqlite3
import logging
import html
from datetime import datetime

import telebot
from telebot import types
from flask import Flask, request

# =============== НАСТРОЙКИ ===============

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))

MONO_CARD = os.getenv("MONO_CARD", "Укажите карту в Render")
PRIVAT_CARD = os.getenv("PRIVAT_CARD", "")
TON_WALLET = os.getenv("TON_WALLET", "")

TON_BUY_PRICE = float(os.getenv("TON_PRICE", "38"))
TON_SELL_PRICE = float(os.getenv("TON_SELL_PRICE", "38"))
STAR_SELL_PRICE = 0.70

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"
BOT_USERNAME = "@QoriionShopBot"

DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN не указан в Render")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

logging.basicConfig(level=logging.INFO)

# Состояния пользователей
states = {}

# =============== БАЗА ДАННЫХ ===============

def db():
    return sqlite3.connect(DB_NAME)


def init_db():
    with db() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            joined TEXT,
            completed INTEGER DEFAULT 0,
            spent REAL DEFAULT 0,
            stars INTEGER DEFAULT 0,
            ton REAL DEFAULT 0
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount REAL,
            total REAL,
            method TEXT,
            details TEXT,
            status TEXT DEFAULT 'Ожидает',
            created TEXT
        )
        """)


def register_user(user):
    with db() as conn:
        conn.execute("""
        INSERT OR IGNORE INTO users
        (user_id, username, first_name, joined)
        VALUES (?, ?, ?, ?)
        """, (
            user.id,
            user.username or "",
            user.first_name or "",
            datetime.now().strftime("%d.%m.%Y")
        ))

        conn.execute("""
        UPDATE users SET username=?, first_name=?
        WHERE user_id=?
        """, (
            user.username or "",
            user.first_name or "",
            user.id
        ))


def get_level(completed):
    if completed >= 25:
        return "👑 Premium VIP"
    if completed >= 10:
        return "💎 VIP клиент"
    if completed >= 5:
        return "🔥 Постоянный клиент"
    if completed >= 1:
        return "⭐ Клиент"
    return "🌱 Новичок"


def create_order(user, product, amount, total, method, details):
    register_user(user)

    with db() as conn:
        cur = conn.execute("""
        INSERT INTO orders
        (user_id, username, product, amount, total,
         method, details, created)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user.id,
            user.username or "",
            product,
            amount,
            total,
            method,
            details,
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))

        return cur.lastrowid


# =============== КЛАВИАТУРЫ ===============

def main_menu():
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=3
    )

    m.row(
        "⭐ Купить Stars",
        "🎁 Premium",
        "💎 Купить TON"
    )

    m.row(
        "👤 Профиль",
        "💰 Продать Stars",
        "⭐ Отзывы"
    )

    m.row(
        "🆘 Поддержка",
        "💸 Продать TON",
        "📦 Мои покупки"
    )

    return m


def back_menu():
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )
    m.row("⬅️ Назад", "❌ Отмена")
    return m


def payment_menu():
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )
    m.row("🏦 Monobank", "🏦 Privat24")
    m.row("💳 Другой банк", "💎 TON Wallet")
    m.row("⬅️ Назад", "❌ Отмена")
    return m


# =============== СООБЩЕНИЯ ===============

def send_home(chat_id):
    text = (
        "✨ <b>QORIIOn SHOP</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Добро пожаловать в магазин!\n\n"
        "⭐ Stars — быстро и удобно\n"
        "🎁 Telegram Premium\n"
        "💎 Покупка и продажа TON\n"
        "💰 Продажа Telegram Stars\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выберите нужный раздел ниже 👇"
    )

    bot.send_message(
        chat_id,
        text,
        parse_mode="HTML",
        reply_markup=main_menu()
    )


def cancel_state(user_id):
    states.pop(user_id, None)


# =============== START ===============

@bot.message_handler(commands=["start"])
def start(message):
    cancel_state(message.from_user.id)
    register_user(message.from_user)
    send_home(message.chat.id)


@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db() as conn:
        rows = conn.execute("""
        SELECT id, user_id, product, amount, total, status
        FROM orders ORDER BY id DESC LIMIT 15
        """).fetchall()

    if not rows:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    for order in rows:
        text = (
            f"🧾 <b>Заказ #{order[0]}</b>\n"
            f"Пользователь: <code>{order[1]}</code>\n"
            f"Товар: {html.escape(str(order[2]))}\n"
            f"Количество: {order[3]}\n"
            f"Сумма: {order[4]} грн\n"
            f"Статус: {html.escape(str(order[5]))}"
        )

        kb = types.InlineKeyboardMarkup()
        kb.row(
            types.InlineKeyboardButton(
                "✅ Выполнен",
                callback_data=f"done_{order[0]}"
            ),
            types.InlineKeyboardButton(
                "❌ Отклонить",
                callback_data=f"reject_{order[0]}"
            )
        )

        bot.send_message(
            message.chat.id,
            text,
            parse_mode="HTML",
            reply_markup=kb
        )


# =============== АДМИН-КНОПКИ ===============

@bot.callback_query_handler(func=lambda c: c.data.startswith(("done_", "reject_")))
def admin_callback(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return

    action, order_id = call.data.split("_", 1)
    order_id = int(order_id)

    with db() as conn:
        order = conn.execute("""
        SELECT user_id, product, amount, total, status
        FROM orders WHERE id=?
        """, (order_id,)).fetchone()

        if not order:
            bot.answer_callback_query(call.id, "Заказ не найден")
            return

        if order[4] != "Ожидает":
            bot.answer_callback_query(call.id, "Заказ уже обработан")
            return

        if action == "done":
            conn.execute("""
            UPDATE orders SET status='Выполнен'
            WHERE id=?
            """, (order_id,))

            conn.execute("""
            UPDATE users SET completed=completed+1,
            spent=spent+?
            WHERE user_id=?
            """, (order[3], order[0]))

            product = str(order[1])

            if "Stars" in product:
                conn.execute("""
                UPDATE users SET stars=stars+?
                WHERE user_id=?
                """, (int(order[2]), order[0]))

            if "TON" in product and "Продажа" not in product:
                conn.execute("""
                UPDATE users SET ton=ton+?
                WHERE user_id=?
                """, (float(order[2]), order[0]))

            status = "Выполнен"

        else:
            conn.execute("""
            UPDATE orders SET status='Отклонён'
            WHERE id=?
            """, (order_id,))
            status = "Отклонён"

    try:
        if status == "Выполнен":
            bot.send_message(
                order[0],
                f"✅ Ваш заказ #{order_id} выполнен!\n"
                "Спасибо за покупку в Qoriion Shop ❤️"
            )

            try:
                bot.send_message(
                    CHANNEL,
                    f"🎉 Новый выполненный заказ!\n\n"
                    f"📦 {html.escape(str(order[1]))}\n"
                    f"💫 Количество: {order[2]}\n\n"
                    f"Спасибо, что выбрали {BOT_USERNAME}, "
                    "приходите ещё!",
                    parse_mode="HTML"
                )
            except Exception:
                logging.exception("Не удалось отправить пост в канал")

        else:
            bot.send_message(
                order[0],
                f"❌ Заказ #{order_id} отклонён.\n"
                f"Если есть вопросы, напишите {SUPPORT}"
            )
    except Exception:
        logging.exception("Не удалось уведомить пользователя")

    try:
        bot.edit_message_reply_markup(
            call.message.chat.id,
            call.message.message_id,
            reply_markup=None
        )
    except Exception:
        pass

    bot.answer_callback_query(call.id, status)


# =============== ПРОФИЛЬ И ИСТОРИЯ ===============

def show_profile(message):
    user_id = message.from_user.id
    register_user(message.from_user)

    with db() as conn:
        row = conn.execute("""
        SELECT completed, spent, stars, ton, joined
        FROM users WHERE user_id=?
        """, (user_id,)).fetchone()

    completed, spent, stars, ton, joined = row

    username = (
        "@" + message.from_user.username
        if message.from_user.username
        else "Не указан"
    )

    text = (
        "👤 <b>ВАШ ПРОФИЛЬ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"👤 Username: {html.escape(username)}\n\n"
        f"🏆 Статус: {get_level(completed)}\n"
        f"📦 Выполнено заказов: {completed}\n"
        f"⭐ Куплено Stars: {stars}\n"
        f"💎 Куплено TON: {ton}\n"
        f"💰 Потрачено: {spent:.2f} грн\n"
        f"📅 Регистрация: {joined}\n"
        "━━━━━━━━━━━━━━━━━━"
    )

    bot.send_message(
        message.chat.id,
        text,
        parse_mode="HTML"
    )


def show_orders(message):
    with db() as conn:
        rows = conn.execute("""
        SELECT id, product, amount, total, status, created
        FROM orders WHERE user_id=?
        ORDER BY id DESC LIMIT 10
        """, (message.from_user.id,)).fetchall()

    if not rows:
        bot.send_message(message.chat.id, "📦 У вас пока нет заказов.")
        return

    text = "📦 <b>ВАШИ ЗАКАЗЫ</b>\n━━━━━━━━━━━━━━━━━━\n"

    for r in rows:
        text += (
            f"\n🧾 Заказ #{r[0]}\n"
            f"Товар: {html.escape(str(r[1]))}\n"
            f"Количество: {r[2]}\n"
            f"Сумма: {r[3]} грн\n"
            f"Статус: {html.escape(str(r[4]))}\n"
            f"Дата: {r[5]}\n"
            "──────────────\n"
        )

    bot.send_message(message.chat.id, text, parse_mode="HTML")


# =============== КАТАЛОГ STARS ===============

STARS_CATALOG = {
    50: 38,
    100: 77,
    150: 113,
    200: 150,
    500: 300,
    1000: 750,
    5000: 3570
}


def stars_catalog(message):
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=3
    )

    m.row("50 ⭐ — 38 грн", "100 ⭐ — 77 грн", "150 ⭐ — 113 грн")
    m.row("200 ⭐ — 150 грн", "500 ⭐ — 300 грн", "1000 ⭐ — 750 грн")
    m.row("5000 ⭐ — 3570 грн")
    m.row("✏️ Своя кількість", "⬅️ Назад")

    bot.send_message(
        message.chat.id,
        "⭐ <b>КАТАЛОГ STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выберите количество звёзд.\n"
        "Или укажите своё количество от 50.\n\n"
        "Доставка после подтверждения оплаты.",
        parse_mode="HTML",
        reply_markup=m
    )


# =============== PREMIUM ===============

PREMIUM_CATALOG = {
    "3 месяца": 659,
    "6 месяцев": 1100,
    "12 месяцев": 1800
}


def premium_catalog(message):
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=3
    )
    m.row("3 месяца — 659 грн", "6 месяцев — 1100 грн")
    m.row("12 месяцев — 1800 грн", "⬅️ Назад")

    bot.send_message(
        message.chat.id,
        "🎁 <b>TELEGRAM PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выберите срок подписки:",
        parse_mode="HTML",
        reply_markup=m
    )


# =============== ОФОРМЛЕНИЕ ЗАКАЗА ===============

def begin_order(message, product, amount, total):
    states[message.from_user.id] = {
        "step": "payment",
        "product": product,
        "amount": amount,
        "total": total
    }

    bot.send_message(
        message.chat.id,
        f"🧾 <b>ВАШ ЗАКАЗ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📦 {html.escape(product)}\n"
        f"🔢 Количество: {amount}\n"
        f"💰 К оплате: {total:.2f} грн\n\n"
        f"Выберите способ оплаты:",
        parse_mode="HTML",
        reply_markup=payment_menu()
    )


def payment_details(message, method):
    uid = message.from_user.id
    state = states.get(uid)

    if not state:
        send_home(message.chat.id)
        return

    state["method"] = method
    state["step"] = "details"

    if method == "🏦 Monobank":
        details = f"💳 Monobank:\n<code>{html.escape(MONO_CARD)}</code>"
    elif method == "🏦 Privat24":
        details = (
            f"💳 Privat24:\n<code>{html.escape(PRIVAT_CARD)}</code>"
            if PRIVAT_CARD else "Напишите администратору для оплаты Privat24."
        )
    elif method == "💎 TON Wallet":
        details = (
            f"💎 TON Wallet:\n<code>{html.escape(TON_WALLET)}</code>"
            if TON_WALLET else "Напишите администратору для оплаты TON."
        )
    else:
        details = f"Для оплаты другим банком напишите {SUPPORT}."

    bot.send_message(
        message.chat.id,
        f"{details}\n\n"
        f"После оплаты отправьте сюда чек или напишите данные платежа.\n"
        f"Заказ будет проверен администратором.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


# =============== ПОКУПКА TON ===============

def buy_ton_start(message):
    states[message.from_user.id] = {"step": "ton_buy"}
    bot.send_message(
        message.chat.id,
        f"💎 <b>ПОКУПКА TON</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Курс магазина: 1 TON = {TON_BUY_PRICE:g} грн.\n\n"
        f"Напишите сумму в гривнах, которую хотите потратить.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


# =============== ПРОДАЖА TON / STARS ===============

def sell_ton_start(message):
    states[message.from_user.id] = {"step": "ton_sell"}
    bot.send_message(
        message.chat.id,
        f"💎 <b>ПРОДАЖА TON</b>\n"
        f"Курс магазина: 1 TON = {TON_SELL_PRICE:g} грн.\n\n"
        "Напишите количество TON, которое хотите продать.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


def sell_stars_start(message):
    states[message.from_user.id] = {"step": "stars_sell"}
    bot.send_message(
        message.chat.id,
        f"⭐ <b>ПРОДАЖА STARS</b>\n"
        f"Магазин покупает Stars по цене "
        f"{STAR_SELL_PRICE:.2f} грн за 1 звезду.\n\n"
        "Напишите количество Stars, которое хотите продать.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


# =============== ОСНОВНОЙ ОБРАБОТЧИК ===============

@bot.message_handler(content_types=["text", "photo"])
def handle_message(message):
    user = message.from_user
    uid = user.id
    register_user(user)

    text = (message.text or "").strip()

    # Навигация обрабатывается раньше состояний
    if text == "⬅️ Назад":
        cancel_state(uid)
        send_home(message.chat.id)
        return

    if text == "❌ Отмена":
        cancel_state(uid)
        bot.send_message(
            message.chat.id,
            "❌ Действие отменено.",
            reply_markup=main_menu()
        )
        return

    if text in ("🏠 Панель", "🏠 Главное меню"):
        cancel_state(uid)
        send_home(message.chat.id)
        return

    # Разделы меню
    if text == "⭐ Купить Stars":
        cancel_state(uid)
        stars_catalog(message)
        return

    if text == "🎁 Premium":
        cancel_state(uid)
        premium_catalog(message)
        return

    if text == "💎 Купить TON":
        cancel_state(uid)
        buy_ton_start(message)
        return

    if text == "💸 Продать TON":
        cancel_state(uid)
        sell_ton_start(message)
        return

    if text == "💰 Продать Stars":
        cancel_state(uid)
        sell_stars_start(message)
        return

    if text == "👤 Профиль":
        cancel_state(uid)
        show_profile(message)
        return

    if text == "📦 Мои покупки":
        cancel_state(uid)
        show_orders(message)
        return

    if text == "⭐ Отзывы":
        cancel_state(uid)
        bot.send_message(
            message.chat.id,
            f"⭐ <b>ОТЗЫВЫ</b>\n\n"
            f"Отзывы покупателей публикуются здесь:\n"
            f"{CHANNEL}",
            parse_mode="HTML",
            reply_markup=main_menu()
        )
        return

    if text == "🆘 Поддержка":
        cancel_state(uid)
        bot.send_message(
            message.chat.id,
            f"🆘 <b>ПОДДЕРЖКА QORIIOn SHOP</b>\n\n"
            f"По вопросам заказов обращайтесь:\n{SUPPORT}",
            parse_mode="HTML",
            reply_markup=main_menu()
        )
        return

    # Выбор Stars из каталога
    if text in (
        "50 ⭐ — 38 грн",
        "100 ⭐ — 77 грн",
        "150 ⭐ — 113 грн",
        "200 ⭐ — 150 грн",
        "500 ⭐ — 300 грн",
        "1000 ⭐ — 750 грн",
        "5000 ⭐ — 3570 грн"
    ):
        parts = text.split(" ⭐")
        amount = int(parts[0])
        total = STARS_CATALOG[amount]
        begin_order(message, "Покупка Stars", amount, total)
        return

    if text == "✏️ Своя кількість":
        states[uid] = {"step": "custom_stars"}
        bot.send_message(
            message.chat.id,
            "Введите количество Stars (минимум 50):",
            reply_markup=back_menu()
        )
        return

    # Выбор Premium
    for period, price in PREMIUM_CATALOG.items():
        if text == f"{period} — {price} грн":
            states[uid] = {
                "step": "premium_username",
                "period": period,
                "price": price
            }
            bot.send_message(
                message.chat.id,
                "Введите Telegram username получателя, например @username:",
                reply_markup=back_menu()
            )
            return

    # Выбор оплаты
    if text in (
        "🏦 Monobank",
        "🏦 Privat24",
        "💳 Другой банк",
        "💎 TON Wallet"
    ):
        if states.get(uid, {}).get("step") != "payment":
            bot.send_message(
                message.chat.id,
                "Сначала выберите товар.",
                reply_markup=main_menu()
            )
            return

        payment_details(message, text)
        return

    state = states.get(uid)

    if not state:
        bot.send_message(
            message.chat.id,
            "Выберите раздел в главном меню 👇",
            reply_markup=main_menu()
        )
        return

    # Ввод количества Stars
    if state["step"] == "custom_stars":
        try:
            amount = int(text)
            if amount < 50 or amount > 1000000:
                raise ValueError

            total = round(amount * 0.77, 2)
            begin_order(message, "Покупка Stars", amount, total)
        except ValueError:
            bot.send_message(
                message.chat.id,
                "Введите целое число от 50 до 1 000 000."
            )
        return

    # Ввод суммы для покупки TON
    if state["step"] == "ton_buy":
        try:
            uah = float(text.replace(",", "."))
            if uah <= 0 or uah > 100000000:
                raise ValueError

            amount = round(uah / TON_BUY_PRICE, 6)
            states.pop(uid, None)
            begin_order(message, "Покупка TON", amount, uah)
        except ValueErr

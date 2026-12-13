
import os
import sqlite3
import logging
import html
from datetime import datetime
from decimal import Decimal, InvalidOperation

import telebot
from telebot import types
from flask import Flask, request

# ==================================================
# НАСТРОЙКИ
# ==================================================

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))

MONO_CARD = os.getenv("MONO_CARD", "Уточните карту у администратора")
PRIVAT_CARD = os.getenv("PRIVAT_CARD", "")
TON_WALLET = os.getenv("TON_WALLET", "")

# Фиксированный курс магазина. Никаких API-запросов.
TON_BUY_RATE = Decimal(os.getenv("TON_BUY_RATE", os.getenv("TON_PRICE", "38")))
TON_SELL_RATE = Decimal(os.getenv("TON_SELL_RATE", "38"))

STAR_SELL_PRICE = Decimal("0.70")

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"
BOT_USERNAME = "@QoriionShopBot"

DB_NAME = "qoriion.db"

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Render")

if TON_BUY_RATE <= 0 or TON_SELL_RATE <= 0:
    raise RuntimeError("Курс TON должен быть больше нуля")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# Состояния пользователей хранятся в памяти.
# После перезапуска бота пользователь может начать действие заново.
states = {}


# ==================================================
# БАЗА ДАННЫХ
# ==================================================

def db():
    return sqlite3.connect(DB_NAME, timeout=20)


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
            UPDATE users
            SET username=?, first_name=?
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
            float(amount),
            float(total),
            method,
            details,
            datetime.now().strftime("%d.%m.%Y %H:%M")
        ))

        return cur.lastrowid


# ==================================================
# КЛАВИАТУРЫ
# ==================================================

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
        "💸 Продать TON"
    )
    m.row(
        "📦 Мои покупки",
        "⭐ Отзывы",
        "🆘 Поддержка"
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


def payout_menu():
    m = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )
    m.row("🏦 Monobank", "🏦 Privat24")
    m.row("💎 TON Wallet")
    m.row("⬅️ Назад", "❌ Отмена")
    return m


# ==================================================
# ОБЩИЕ ФУНКЦИИ
# ==================================================

def cancel_state(user_id):
    states.pop(user_id, None)


def send_home(chat_id):
    text = (
        "✨ <b>QORIIOn SHOP</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Добро пожаловать в магазин!\n\n"
        "⭐ Покупка Telegram Stars\n"
        "🎁 Telegram Premium\n"
        "💎 Покупка и продажа TON\n"
        "💰 Продажа Telegram Stars\n\n"
        f"💎 Курс покупки TON: 1 TON = {TON_BUY_RATE} грн\n"
        f"💎 Курс продажи TON: 1 TON = {TON_SELL_RATE} грн\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выберите нужный раздел 👇"
    )

    bot.send_message(
        chat_id,
        text,
        parse_mode="HTML",
        reply_markup=main_menu()
    )


def parse_number(value):
    value = str(value).strip().replace(",", ".").replace(" ", "")
    number = Decimal(value)

    if not number.is_finite():
        raise ValueError("Некорректное число")

    return number


def safe_decimal(value):
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal("0")


# ==================================================
# КОМАНДА START
# ==================================================

@bot.message_handler(commands=["start"])
def start(message):
    cancel_state(message.from_user.id)
    register_user(message.from_user)
    send_home(message.chat.id)


# ==================================================
# АДМИН-ПАНЕЛЬ
# ВАЖНО: обработчик находится до общего обработчика текста.
# ==================================================

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db() as conn:
        rows = conn.execute("""
            SELECT id, user_id, product, amount, total,
                   method, details, status, created
            FROM orders
            ORDER BY id DESC
            LIMIT 20
        """).fetchall()

    if not rows:
        bot.send_message(message.chat.id, "📭 Заказов пока нет.")
        return

    for order in rows:
        text = (
            f"🧾 <b>Заказ #{order[0]}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"🆔 Пользователь: <code>{order[1]}</code>\n"
            f"📦 Товар: {html.escape(str(order[2]))}\n"
            f"🔢 Количество: {order[3]}\n"
            f"💰 Сумма: {order[4]:g} грн\n"
            f"💳 Метод: {html.escape(str(order[5] or 'Не указан'))}\n"
            f"📝 Данные: {html.escape(str(order[6] or 'Нет'))}\n"
            f"📌 Статус: {html.escape(str(order[7]))}\n"
            f"🕒 Дата: {html.escape(str(order[8]))}"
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


# ==================================================
# ОБРАБОТКА АДМИН-КНОПОК
# ==================================================

@bot.callback_query_handler(
    func=lambda c: c.data.startswith(("done_", "reject_"))
)
def admin_callback(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return

    action, order_id_text = call.data.split("_", 1)

    try:
        order_id = int(order_id_text)
    except ValueError:
        bot.answer_callback_query(call.id, "Некорректный заказ")
        return

    with db() as conn:
        order = conn.execute("""
            SELECT user_id, product, amount, total, status
            FROM orders
            WHERE id=?
        """, (order_id,)).fetchone()

        if not order:
            bot.answer_callback_query(call.id, "Заказ не найден")
            return

        if order[4] != "Ожидает":
            bot.answer_callback_query(call.id, "Заказ уже обработан")
            return

        product = str(order[1])
        is_sale = "Продажа" in product

        if action == "done":
            conn.execute("""
                UPDATE orders
                SET status='Выполнен'
                WHERE id=?
            """, (order_id,))

            # Покупки учитываются в потраченной сумме.
            # Продажи не увеличивают сумму расходов.
            if not is_sale:
                conn.execute("""
                    UPDATE users
                    SET completed=completed+1,
                        spent=spent+?
                    WHERE user_id=?
                """, (order[3], order[0]))

            if "Stars" in product and not is_sale:
                conn.execute("""
                    UPDATE users
                    SET stars=stars+?
                    WHERE user_id=?
                """, (int(order[2]), order[0]))

            if "TON" in product and not is_sale:
                conn.execute("""
                    UPDATE users
                    SET ton=ton+?
                    WHERE user_id=?
                """, (float(order[2]), order[0]))

            status = "Выполнен"

        else:
            conn.execute("""
                UPDATE orders
                SET status='Отклонён'
                WHERE id=?
            """, (order_id,))
            status = "Отклонён"

    try:
        if status == "Выполнен":
            bot.send_message(
                order[0],
                f"✅ Ваш заказ #{order_id} выполнен!\n\n"
                "Спасибо, что выбрали Qoriion Shop ❤️"
            )

            try:
                bot.send_message(
                    CHANNEL,
                    "🎉 <b>Новый выполненный заказ!</b>\n\n"
                    f"📦 {html.escape(product)}\n"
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


# ==================================================
# ПРОФИЛЬ
# ==================================================

def show_profile(message):
    user_id = message.from_user.id
    register_user(message.from_user)

    with db() as conn:
        row = conn.execute("""
            SELECT completed, spent, stars, ton, joined
            FROM users
            WHERE user_id=?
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
        f"💎 Куплено TON: {ton:g}\n"
        f"💰 Потрачено: {spent:.2f} грн\n"
        f"📅 Регистрация: {joined}\n"
        "━━━━━━━━━━━━━━━━━━"
    )

    bot.send_message(
        message.chat.id,
        text,
        parse_mode="HTML",
        reply_markup=main_menu()
    )


# ==================================================
# ИСТОРИЯ ЗАКАЗОВ
# ==================================================

def show_orders(message):
    with db() as conn:
        rows = conn.execute("""
            SELECT id, product, amount, total, status, created
            FROM orders
            WHERE user_id=?
            ORDER BY id DESC
            LIMIT 10
        """, (message.from_user.id,)).fetchall()

    if not rows:
        bot.send_message(
            message.chat.id,
            "📦 У вас пока нет заказов.",
            reply_markup=main_menu()
        )
        return

    text = "📦 <b>ВАШИ ЗАКАЗЫ</b>\n━━━━━━━━━━━━━━━━━━\n"

    for r in rows:
        text += (
            f"\n🧾 Заказ #{r[0]}\n"
            f"Товар: {html.escape(str(r[1]))}\n"
            f"Количество: {r[2]}\n"
            f"Сумма: {r[3]:g} грн\n"
            f"Статус: {html.escape(str(r[4]))}\n"
            f"Дата: {html.escape(str(r[5]))}\n"
            "──────────────\n"
        )

    bot.send_message(
        message.chat.id,
        text,
        parse_mode="HTML",
        reply_markup=main_menu()
    )


# ==================================================
# КАТАЛОГ STARS
# ==================================================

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

    m.row(
        "50 ⭐ — 38 грн",
        "100 ⭐ — 77 грн",
        "150 ⭐ — 113 грн"
    )
    m.row(
        "200 ⭐ — 150 грн",
        "500 ⭐ — 300 грн",
        "1000 ⭐ — 750 грн"
    )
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


# ==================================================
# PREMIUM
# ==================================================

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

    m.row(
        "3 месяца — 659 грн",
        "6 месяцев — 1100 грн",
        "12 месяцев — 1800 грн"
    )
    m.row("⬅️ Назад")

    bot.send_message(
        message.chat.id,
        "🎁 <b>TELEGRAM PREMIUM</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выберите срок подписки:",
        parse_mode="HTML",
        reply_markup=m
    )


# ==================================================
# ОФОРМЛЕНИЕ ПОКУПКИ
# ==================================================

def begin_order(message, product, amount, total):
    states[message.from_user.id] = {
        "step": "payment",
        "product": product,
        "amount": amount,
        "total": total
    }

    bot.send_message(
        message.chat.id,
        "🧾 <b>ВАШ ЗАКАЗ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 {html.escape(product)}\n"
        f"🔢 Количество: {amount}\n"
        f"💰 К оплате: {total:.2f} грн\n\n"
        "Выберите способ оплаты:",
        parse_mode="HTML",
        reply_markup=payment_menu()
    )


def payment_details(message, method):
    uid = message.from_user.id
    state = states.get(uid)

    if not state or state.get("step") != "payment":
        cancel_state(uid)
        send_home(message.chat.id)
        return

    state["method"] = method
    state["step"] = "proof"

    if method == "🏦 Monobank":
        details = (
            "💳 <b>Monobank</b>\n"
            f"<code>{html.escape(MONO_CARD)}</code>"
        )

    elif method == "🏦 Privat24":
        details = (
            "💳 <b>Privat24</b>\n"
            f"<code>{html.escape(PRIVAT_CARD)}</code>"
            if PRIVAT_CARD
            else f"Для оплаты Privat24 напишите {SUPPORT}."
        )

    elif method == "💎 TON Wallet":
        details = (
            "💎 <b>TON Wallet</b>\n"
            f"<code>{html.escape(TON_WALLET)}</code>"
            if TON_WALLET
            else f"Для оплаты TON напишите {SUPPORT}."
        )

    else:
        details = f"Для оплаты другим банком напишите {SUPPORT}."

    bot.send_message(
        message.chat.id,
        f"{details}\n\n"
        "После оплаты отправьте сюда чек или данные платежа.\n"
        "Заказ будет отправлен администратору на проверку.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


# ==================================================
# ПОКУПКА TON
# ==================================================

def buy_ton_start(message):
    states[message.from_user.id] = {"step": "ton_buy"}

    bot.send_message(
        message.chat.id,
        "💎 <b>ПОКУПКА TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Курс магазина: 1 TON = {TON_BUY_RATE} грн.\n\n"
        "Напишите сумму в гривнах, которую хотите потратить.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


# ==================================================
# ПРОДАЖА TON И STARS
# ==================================================

def sell_ton_start(message):
    states[message.from_user.id] = {"step": "ton_sell"}

    bot.send_message(
        message.chat.id,
        "💎 <b>ПРОДАЖА TON</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Курс магазина: 1 TON = {TON_SELL_RATE} грн.\n\n"
        "Напишите количество TON, которое хотите продать.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


def sell_stars_start(message):
    states[message.from_user.id] = {"step": "stars_sell"}

    bot.send_message(
        message.chat.id,
        "⭐ <b>ПРОДАЖА STARS</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Цена магазина: {STAR_SELL_PRICE} грн за 1 Star.\n\n"
        "Напишите количество Stars, которое хотите продать.",
        parse_mode="HTML",
        reply_markup=back_menu()
    )


def ask_payout_method(message, product, amount, total):
    states[message.from_user.id] = {
        "step": "payout_method",
        "product": product,
        "amount": amount,
        "total": total
    }

    bot.send_message(
        message.chat.id,
        "💰 <b>СУММА К ВЫПЛАТЕ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📦 {html.escape(product)}\n"
        f"🔢 Количество: {amount}\n"
        f"💵 К выплате: {total:.2f} грн\n\n"
        "Выберите способ получения выплаты:",
        parse_mode="HTML",
        reply_markup=payout_menu()
    )


# ==================================================
# ГЛАВНЫЙ ОБРАБОТЧИК СООБЩЕНИЙ
# ==================================================

@bot.message_handler(content_types=["text", "photo"])
def handle_message(message):
    user = message.from_user
    uid = user.id
    register_user(user)

    text = (message.text or "").strip()

    # ------------------------------------------------
    # НАВИГАЦИЯ — ВСЕГДА ПЕРВАЯ
    # ----------------

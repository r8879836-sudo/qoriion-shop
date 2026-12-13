
import os
import sqlite3
import logging
import html
import telebot
from telebot import types
from flask import Flask, request

# =============== НАСТРОЙКИ ===============

TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7344000420"))
MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()

CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"
TON_PRICE = 38
SELL_STARS_RATE = 0.70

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

# =============== БАЗА ДАННЫХ ===============

def db():
    conn = sqlite3.connect("qoriion.db")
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


def create_order(user_id, kind, description, amount,
                 total, method, details):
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


# =============== КЛАВИАТУРЫ ===============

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
            "💳 Monobank", callback_data="pay_mono"
        ),
        types.InlineKeyboardButton(
            "💎 TON Wallet", callback_data="pay_ton"
        )
    )
    kb.add(types.InlineKeyboardButton(
        "↩️ Отмена", callback_data="cancel"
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


# =============== ЗАЯВКИ ===============

def start_payment(uid, data):
    data["step"] = "payment_method"
    states[uid] = data

    bot.send_message(
        uid,
        "🖤 <b>Выбери способ оплаты</b>",
        parse_mode="HTML",
        reply_markup=payment_keyboard()
    )


def notify_admin(order_id, proof=None):
    order = get_order(order_id)
    if not order:
        return

    message = (
        f"🛍 <b>НОВАЯ ЗАЯВКА QORIIION SHOP</b>\n\n"
        f"🆔 Заказ: #{order_id}\n"
        f"📌 Тип: {html.escape(order['kind'])}\n"
        f"📦 Товар: {html.escape(order['description'])}\n"
        f"🔢 Количество: {order['amount']}\n"
        f"💰 Сумма: {order['total']:.2f} грн\n"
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

    if proof and proof.photo:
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
        f"🖤 <b>Заявка #{order_id} создана!</b>\n\n"
        "Подтверждение отправлено администратору.\n"
        "После проверки оплаты заказ будет обработан.\n\n"
        "Спасибо, что выбрали @QoriionShopBot, приходите ещё!",
        parse_mode="HTML",
        reply_markup=main_menu()
    )
    return True


# =============== START ===============

@bot.message_handler(commands=["start"])
def start(message):
    states.pop(message.from_user.id, None)

    bot.send_message(
        message.chat.id,
        "🖤 <b>Q O R I I O N   S H O P</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Добро пожаловать в наш магазин!\n\n"
        "⭐ Telegram Stars\n"
        "💎 Telegram Premium\n"
        "💠 TON / Gram\n\n"
        "<i>Выбери нужный раздел ниже.</i>",
        parse_mode="HTML",
        reply_markup=main_menu()
    )


# =============== CALLBACKS ===============

@bot.callback_query_handler(func=lambda call: True)
def callbacks(call):
    uid = call.from_user.id
    data = states.get(uid, {})

    # Выбор Stars
    if call.data.startswith("stars_"):
        amount = int(call.data.split("_")[1])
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

    # Выбор Premium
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
            "💎 Напиши Telegram username получателя Premium."
        )
        return

    # Отмена
    if call.data == "cancel":
        states.pop(uid, None)
        bot.answer_callback_query(call.id, "Отменено")
        bot.send_message(
            uid, "Главное меню:",
            reply_markup=main_menu()
        )
        return

    # Выбор оплаты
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
                f"💳 <b>Monobank</b>\n\n"
                f"Карта: <code>{html.escape(MONO_CARD or 'Не настроена')}</code>"
            )
        else:
            details = (
                f"💎 <b>TON Wallet</b>\n\n"
                f"Кошелёк:\n<code>{html.escape(TON_WALLET or 'Не настроен')}</code>"
            )

        bot.answer_callback_query(call.id)
        bot.send_message(
            uid,
            details +
            "\n\nПосле оплаты отправь скриншот квитанции "
            "или текст подтверждения.",
            parse_mode="HTML"
        )
        return

    # Действия администратора
    if call.data.startswith(("paid_", "reject_", "done_")):
        if uid != ADMIN_ID:
            bot.answer_callback_query(call.id, "Нет доступа")
            return

        action, order_id_text = call.data.split("_", 1)
        order_id = int(order_id_text)
        order = get_order(order_id)

        if not order:
            bot.answer_callback_query(call.id, "Заказ не найден")
            return

        if action == "paid":
            update_order(order_id, "Оплата подтверждена")
            bot.send_message(
                order["user_id"],
                f"✅ Оплата заказа #{order_id} подтверждена!"
            )
            bot.answer_callback_query(call.id, "Оплата подтверждена")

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
            bot.send_message(
                order["user_id"],
                f"🎉 Заказ #{order_id} выполнен!\n"
                "Спасибо за покупку!"
            )

            try:
                bot.send_message(
                    CHANNEL,
                    "🖤 <b>QORIIION SHOP</b>\n\n"
                    "🎉 Новый заказ успешно выполнен!\n\n"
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


# =============== СООБЩЕНИЯ ===============

@bot.message_handler(content_types=["text", "photo"])
def messages(message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    data = states.get(uid)

    if data:
        step = data.get("step")

        if step == "receipt":
            create_receipt_order(message)
            return

        if step == "ton_buy_amount":
            try:
                amount = int(text)
                if amount <= 0 or amount > 100000:
                    raise ValueError
            except ValueError:
                bot.send_message(uid, "Введи количество Gram целым числом от 1 до 100000.")
                return

            start_payment(uid, {
                "kind": "Покупка TON",
                "description": f"{amount} Gram",
                "amount": amount,
                "total": amount * TON_PRICE,
                "details": ""
            })
            return

        if step == "premium_username":
            username = text.replace("@", "").strip()
            if not username or " " in username:
                bot.send_message(uid, "Введи корректный username.")
                return

            data["details"] = "@" + username
            start_payment(uid, data)
            return

        if step == "sell_ton_amount":
            try:
                amount = float(text.replace(",", "."))
                if amount <= 0 or amount > 100000:
                    raise ValueError
            except ValueError:
                bot.send_message(uid, "Введи корректное количество TON.")
                return

            states[uid] = {
                "step": "sell_ton_method",
                "kind": "Продажа TON",
                "description": f"{amount:g} TON",
                "amount": amount
            }

            kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
            kb.row("💳 На Monobank", "💎 На TON Wallet")
            kb.row("↩️ Назад")
            bot.send_message(
                uid,
                "Выбери способ получения выплаты:",
                reply_markup=kb
            )
            return

        if step == "sell_ton_method":
            if text == "💳 На Monobank":
                data["method"] = "Выплата Monobank"
            elif text == "💎 На TON Wallet":
                data["method"] = "Выплата TON Wallet"
            else:
                bot.send_message(uid, "Выбери способ кнопкой.")
                return

            data["step"] = "sell_ton_details"
            bot.send_message(uid, "Отправь номер карты или TON-кошелёк.")
            return

        if step == "sell_ton_details":
            order_id = create_order(
                uid, data["kind"], data["description"],
                data["amount"], 0, data["method"], text
            )
            states.pop(uid, None)
            notify_admin(order_id)
            bot.send_message(
                uid,
                f"🖤 Заявка #{order_id} отправлена!\n"
                "Администратор уточнит курс и сумму выплаты.",
                reply_markup=main_menu()
            )
            return

        if step == "sell_stars_amount":
            try:
                amount = int(text)
                if amount <= 0 or amount > 100000:
                    raise ValueError
            except ValueError:
                bot.send_message(uid, "Введи корректное количество Stars.")
                return

            total = round(amount * SELL_STARS_RATE, 2)
            states[uid] = {
                "step": "sell_stars_method",
                "kind": "Продажа Stars",
                "description": f"{amount} Stars",
                "amount": amount,
                "total": total
            }

            kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
            kb.row("💳 На Monobank", "💎 На TON Wallet")
            kb.row("↩️ Назад")
            bot.send_message(
                uid,
                f"За {amount} Stars получится {total:.2f} грн.\n"
                "Выбери способ выплаты:",
                reply_markup=kb
            )
            return

        if step == "sell_stars_method":
            if text == "💳 На Monobank":
                data["method"] = "Выплата Monobank"
            elif text == "💎 На TON Wallet":
                data["method"] = "Выплата TON Wallet"
            else:
                bot.send_message(uid, "Выбери способ кнопкой.")
                return

            data["step"] = "sell_stars_details"
            bot.send_message(uid, "Отправь номер карты или TON-кошелёк.")
            return

        if step == "sell_stars_details":
            order_id = create_order(
                uid, data["kind"], data["description"],
                data["amount"], data["total"], data["method"], text
            )
            states.pop(uid, None)
            notify_admin(order_id)
            bot.send_message(
                uid,
                f"🖤 Заявка #{order_id} отправлена!\n"
                "Сначала мы проверим получение Stars, затем выполним выплату.",
                reply_markup=main_menu()
            )
            return

    # Главное меню
    if text == "⭐ Купить Stars":
        kb = types.InlineKeyboardMarkup()
        for amount, price in STARS_PRICES.items():
            kb.add(types.InlineKeyboardButton(
                f"{amount} ⭐ — {price} грн",
                callback_data=f"stars_{amount}"
            ))

        bot.send_message(
            uid,
            "⭐ <b>КАТАЛОГ STARS</b>\n\nВыбери количество:",
            parse_mode="HTML",
            reply_markup=kb
        )

    elif text == "💎 Купить Premium":
        kb = types.InlineKeyboardMarkup()
        for period, price in PREMIUM_PRICES.items():
            months = period.split()[0]
            kb.add(types.InlineKeyboardButton(
                f"{period} — {price} грн",
                callback_data=f"premium_{months}"
            ))

        bot.send_message(
            uid,
            "💎 <b>TELEGRAM PREMIUM</b>\n\nВыбери подписку:",
            parse_mode="HTML",
            reply_markup=kb
        )

    elif text == "💠 Купить TON":
        states[uid] = {"step": "ton_buy_amount"}
        bot.send_message(
            uid,
            "💠 <b>ПОКУПКА TON / GRAM</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"Цена: <b>1 Gram = {TON_PRICE} грн</b>\n\n"
            "Напиши, сколько Gram хочешь купить.\n"
            "Например: 10",
            parse_mode="HTML"
        )

    elif text == "💰 Продать TON":
        states[uid] = {"step": "sell_ton_amount"}
        bot.send_message(
            uid,
            "💰 <b>ПРОДАЖА TON</b>\n\n"
            "Напиши, сколько TON хочешь продать.\n"
            "Курс и сумму выплаты подтвердит администратор.",
            parse_mode="HTML"
        )

    elif text == "💸 Продать Stars":
        states[uid] = {"step": "sell_stars_amount"}
        bot.send_message(
            uid,
            f"💸 <b>ПРОДАЖА STARS</b>\n\n"
            f"Выкуп: 1 Star = {SELL_STARS_RATE:.2f} грн.\n"
            "Напиши количество Stars.",
            parse_mode="HTML"
        )

    elif text == "🧮 Калькулятор":
        bot.send_message(
            uid,
            "🧮 <b>КАЛЬКУЛЯТОР TON</b>\n\n"
            f"1 Gram = {TON_PRICE} грн\n"
            f"10 Gram = {10 * TON_PRICE} грн\n"
            f"50 Gram = {50 * TON_PRICE} грн\n"
            f"100 Gram = {100 * TON_PRICE} грн",
            parse_mode="HTML"
        )

    elif text == "👤 Профиль":
        bot.send_message(
            uid,
            f"👤 Твой Telegram ID: <code>{uid}</code>",
            parse_mode="HTML"
        )

    elif text == "📦 Мои покупки":
        with db() as conn:
            orders = conn.execute(
                "SELECT id, description, total, status "
                "FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",
                (uid,)
            ).fetchall()

        if not orders:
            bot.send_message(uid, "📦 У тебя пока нет заявок.")
        else:
            result = "📦 <b>ТВОИ ЗАЯВКИ</b>\n\n"
            for order in orders:
                result += (
                    f"#{order['id']} — {html.escape(order['description'])}\n"
                    f"Сумма: {order['total']:.2f} грн\n"
                    f"Статус: {html.escape(order['status'])}\n\n"
                )
            bot.send_message(uid, result, parse_mode="HTML")

    elif text == "⭐ Отзывы":
        bot.send_message(uid, "⭐ Отзывы: https://t.me/Qoriion_Shop")

    elif text == "🆘 Поддержка":
        bot.send_message(uid, f"🆘 Поддержка: {SUPPORT}")

    elif text == "↩️ Назад":
        states.pop(uid, None)
        bot.send_message(uid, "Главное меню:", reply_markup=main_menu())

    else:
        bot.send_message(
            uid,
            "Выбери раздел кнопками меню.",
            reply_markup=main_menu()
        )


# =============== АДМИН ===============

@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    with db

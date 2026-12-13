
import os
import json
import time
import sqlite3
import logging
import urllib.request

import telebot
from telebot import types
from flask import Flask, request

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()
MONO_CARD = os.getenv("MONO_CARD", "").strip()
TON_WALLET = os.getenv("TON_WALLET", "").strip()

ADMIN_ID = 7344000420
CHANNEL = "@Qoriion_Shop"
SUPPORT = "@qoriion"

if not TOKEN or not WEBHOOK_URL:
    raise RuntimeError("BOT_TOKEN or RENDER_EXTERNAL_URL missing")

bot = telebot.TeleBot(TOKEN, threaded=False)
app = Flask(__name__)

# База заказов
db = sqlite3.connect("qoriion.db", check_same_thread=False)
db.execute("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    kind TEXT,
    amount TEXT,
    price TEXT,
    method TEXT,
    details TEXT,
    status TEXT
)
""")
db.commit()

states = {}

STARS = {
    "50": 38,
    "100": 77,
    "150": 113,
    "200": 150,
    "500": 300,
    "1000": 750,
    "5000": 3570
}

PREMIUM = {
    "3 месяца": 659,
    "6 месяцев": 1100,
    "12 месяцев": 1800
}


def main_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row("🏠 Панель", "👤 Профиль")
    m.row("⭐ Купить Stars", "💎 Купить Premium")
    m.row("💎 Купить TON", "🧮 Калькулятор")
    m.row("💰 Продать Stars", "⭐ Отзывы")
    m.row("🆘 Поддержка")
    return m


def get_rate():
    url = "https://api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=uah"
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "QoriionShop/1.0"}
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
        return float(data["the-open-network"]["uah"])
    except Exception:
        return None


def new_order(user, kind, amount, price, method, details=""):
    cur = db.execute(
        """INSERT INTO orders
        (user_id, username, kind, amount, price, method, details, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            user.id,
            user.username or "",
            kind,
            str(amount),
            str(price),
            method,
            details,
            "Ожидает оплаты"
        )
    )
    db.commit()
    return cur.lastrowid


def admin_order(order_id):
    row = db.execute(
        "SELECT * FROM orders WHERE id=?", (order_id,)
    ).fetchone()

    if not row:
        return

    _, uid, username, kind, amount, price, method, details, status = row

    text = (
        f"🛒 ЗАКАЗ №{order_id}\n\n"
        f"Раздел: {kind}\n"
        f"Количество: {amount}\n"
        f"Сумма: {price}\n"
        f"Оплата: {method}\n"
        f"Данные: {details}\n"
        f"Статус: {status}\n"
        f"ID покупателя: {uid}"
    )

    markup = types.InlineKeyboardMarkup()
    markup.row(
        types.InlineKeyboardButton(
            "✅ Оплата получена",
            callback_data=f"paid_{order_id}"
        ),
        types.InlineKeyboardButton(
            "❌ Отклонить",
            callback_data=f"reject_{order_id}"
        )
    )
    bot.send_message(ADMIN_ID, text, reply_markup=markup)


def payment_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True)
    m.row("💳 Monobank", "💎 TON")
    m.row("↩️ Назад")
    return m


def ask_payment(message, kind, amount, price):
    states[message.chat.id] = {
        "step": "payment",
        "kind": kind,
        "amount": amount,
        "price": price
    }
    bot.send_message(
        message.chat.id,
        f"Заказ: {kind}\nКоличество: {amount}\nЦена: {price} грн\n\n"
        "Выбери способ оплаты:",
        reply_markup=payment_menu()
    )


def show_payment(message, method):
    data = states.get(message.chat.id)
    if not data:
        return

    if method == "💳 Monobank":
        details = MONO_CARD
        text = (
            f"💳 Перевод Monobank\n\n"
            f"Сумма: {data['price']} грн\n"
            f"Карта:\n{MONO_CARD}\n\n"
            "После оплаты отправь сюда скриншот квитанции."
        )
    else:
        rate = get_rate()
        if not rate:
            bot.send_message(
                message.chat.id,
                "Не удалось получить курс TON. Попробуй позже."
            )
            return

        ton = float(data["price"]) / rate
        details = TON_WALLET
        text = (
            f"💎 Оплата TON\n\n"
            f"Сумма: {data['price']} грн\n"
            f"Курс: 1 TON = {rate:.2f} грн\n"
            f"К оплате: {ton:.4f} TON\n\n"
            f"Кошелёк:\n{TON_WALLET}\n\n"
            "После перевода отправь скриншот квитанции."
        )

    data["step"] = "receipt"
    data["method"] = method
    data["details"] = details

    bot.send_message(message.chat.id, text)


@bot.message_handler(commands=["start"])
def start(message):
    states.pop(message.chat.id, None)
    bot.send_message(
        message.chat.id,
        "👋 Добро пожаловать в Qoriion Shop!\n\nВыбери раздел:",
        reply_markup=main_menu()
    )


@bot.message_handler(commands=["admin"])
def admin(message):
    if message.from_user.id != ADMIN_ID:
        return

    rows = db.execute(
        "SELECT id, kind, amount, price, status FROM orders "
        "ORDER BY id DESC LIMIT 20"
    ).fetchall()

    if not rows:
        bot.send_message(message.chat.id, "Заказов пока нет.")
        return

    text = "📋 Последние заказы:\n\n"
    for r in rows:
        text += (
            f"№{r[0]} | {r[1]} | {r[2]} | {r[3]} грн\n"
            f"Статус: {r[4]}\n\n"
        )
    bot.send_message(message.chat.id, text)


@bot.callback_query_handler(func=lambda c: True)
def callbacks(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Нет доступа")
        return

    action, order_id = call.data.split("_")
    order_id = int(order_id)

    row = db.execute(
        "SELECT user_id, kind, amount, price FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()

    if not row:
        bot.answer_callback_query(call.id, "Заказ не найден")
        return

    uid, kind, amount, price = row

    if action == "paid":
        db.execute(
            "UPDATE orders SET status=? WHERE id=?",
            ("Оплата подтверждена", order_id)
        )
        db.commit()

        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton(
            "📦 Отметить выполнение",
            callback_data=f"done_{order_id}"
        ))
        bot.edit_message_reply_markup(
            call.message.chat.id,
            call.message.message_id,
            reply_markup=m
        )
        bot.send_message(
            uid,
            "✅ Оплата подтверждена!\n"
            "Заказ принят в обработку. Ожидай выполнения."
        )

    elif action == "done":
        db.execute(
            "UPDATE orders SET status=? WHERE id=?",
            ("Выполнен", order_id)
        )
        db.commit()

        bot.send_message(
            uid,
            "🎉 Твой заказ выполнен! Спасибо за покупку.\n\n"
            "Оставь отзыв одним сообщением:"
        )
        states[uid] = {"step": "review"}

        try:
            bot.send_message(
                CHANNEL,
                f"⭐ Покупка успешно выполнена!\n\n"
                f"Покупатель получил {amount} ({kind}).\n\n"
                f"Спасибо, что выбрали @QoriionShopBot, "
                f"приходите ещё! ❤️"
            )
        except Exception:
            logging.exception("Channel post failed")

    elif action == "reject":
        db.execute(
            "UPDATE orders SET status=? WHERE id=?",
            ("Отклонён", order_id)
        )
        db.commit()
        bot.send_message(uid, "❌ Заказ отклонён. Напиши в поддержку.")
        bot.edit_message_reply_markup(
            call.message.chat.id,
            call.message.message_id,
            reply_markup=None
        )

    bot.answer_callback_query(call.id, "Готово")


@bot.message_handler(content_types=["photo"])
def receipt(message):
    data = states.get(message.chat.id)
    if not data or data.get("step") != "receipt":
        return

    order_id = new_order(
        message.from_user,
        data["kind"],
        data["amount"],
        data["price"],
        data["method"],
        data["details"]
    )

    bot.send_message(
        message.chat.id,
        f"📩 Чек получен. Номер заказа: {order_id}\n"
        "Ожидай проверки оплаты."
    )

    bot.forward_message(
        ADMIN_ID,
        message.chat.id,
        message.message_id
    )
    admin_order(order_id)
    states.pop(message.chat.id, None)


@bot.message_handler(func=lambda m: True)
def messages(message):
    uid = message.chat.id
    text = (message.text or "").strip()
    data = states.get(uid)

    if data:
        if data["step"] == "payment":
            if text in ("💳 Monobank", "💎 TON"):
                show_payment(message, text)
            elif text == "↩️ Назад":
                states.pop(uid, None)
                bot.send_message(uid, "Главное меню:", reply_markup=main_menu())
            return

        if data["step"] == "ton_amount":
            try:
                amount = float(text.replace(",", "."))
                if amount <= 0:
                    raise ValueError()
            except ValueError:
                bot.send_message(uid, "Введи сумму в гривнах числом.")
                return

            rate = get_rate()
            if not rate:
                bot.send_message(uid, "Не удалось получить курс TON. Попробуй позже.")
                return

            ton = amount / rate
            data["amount"] = f"{ton:.4f} TON"
            data["price"] = amount
            data["step"] = "ton_wallet"
            bot.send_message(
                uid,
                f"Сумма: {amount:.2f} грн\n"
                f"Курс: 1 TON = {rate:.2f} грн\n"
                f"К выдаче: {ton:.4f} TON\n\n"
                "Отправь адрес своего TON-кошелька:"
            )
            return

        if data["step"] == "ton_wallet":
            order_id = new_order(
                message.from_user,
                "Покупка TON",
                data["amount"],
                data["price"],
                "Monobank",
                text
            )
            bot.send_message(
                uid,
                f"Заявка №{order_id} создана. Переведи {data['price']} грн "
                f"на карту:\n{MONO_CARD}\n\n"
                "Отправь чек сюда."
            )
            data.update({
                "step": "receipt",
                "kind": "Покупка TON",
                "amount": data["amount"],
                "method": "Monobank",
                "details": text
            })
            # Заявка будет создана повторно после получения чека.
            return

        if data["step"] == "sell_amount":
            try:
                amount = int(text)
                if amount <= 0:
                    raise ValueError()
            except ValueError:
                bot.send_message(uid, "Введи количество Stars целым числом.")
                return

            payout = amount * 0.7
            data.update({
                "amount": amount,
                "price": payout,
                "step": "sell_method"
            })
            m = types.ReplyKeyboardMarkup(resize_keyboard=True)
            m.row("💳 Выплата на карту", "💎 Выплата в TON")
            bot.send_message(
                uid,
                f"За {amount} ⭐ выплата составит {payout:.2f} грн.\n"
                "Выбери способ выплаты:",
                reply_markup=m
            )
            return

        if data["step"] == "sell_method":
            if text not in ("💳 Выплата на карту", "💎 Выплата в TON"):
                bot.send_message(uid, "Выбери способ выплаты кнопкой.")
                return
            data["method"] = text
            data["step"] = "sell_details"
            bot.send_message(uid, "Отправь номер карты или адрес TON-кошелька.")
            return

        if data["step"] == "sell_details":
            order_id = new_order(
                message.from_user,
                "Продажа Stars",
                data["amount"],
                data["price"],
                data["method"],
                text
            )
            bot.send_message(
                uid,
                f"📩 Заявка на продажу создана: №{order_id}\n"
                "После проверки получения Stars администратор рассмотрит выплату.",
                reply_markup=main_menu()
            )
            admin_order(order_id)
            states.pop(uid, None)
            return

        if data["step"] == "review":
            try:
                bot.send_message(
                    CHANNEL,
                    f"⭐ Новый отзыв о Qoriion Shop:\n\n"
                    f"«{text}»\n\n"
                    f"Спасибо, что выбрали @QoriionShopBot, приходите ещё! ❤️"
                )
                bot.send_message(uid, "Спасибо за отзыв! ❤️", reply_markup=main_menu())
            except Exception:
                bot.send_message(uid, "Не удалось опубликовать отзыв. Напиши в поддержку.")
            states.pop(uid, None)
            return

    if text in ("🏠 Панель", "⬅️ Назад"):
        bot.send_message(uid, "Главное меню:", reply_markup=main_menu())

    elif text == "👤 Профиль":
        count = db.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id=? AND status='Выполнен'",
            (message.from_user.id,)
        ).fetchone()[0]
        bot.send_message(
            uid,
            f"👤 Твой профиль\n\n"
            f"ID: {message.from_user.id}\n"
            f"Покупок выполнено: {count}"
        )

    elif text == "⭐ Купить Stars":
        m = types.ReplyKeyboardMarkup(resize_keyboard=True)
        for amount, price in STARS.items():
            m.add(f"{amount} ⭐ — {price} грн")
        m.add("↩️ Назад")
        bot.send_message(uid, "Выбери количество Stars:", reply_markup=m)

    elif text in [f"{a} ⭐ — {p} грн" for a, p in STARS.items()]:
        amount = text.split(" ⭐")[0]
        ask_payment(message, "Stars", amount, STARS[amount])

    elif text == "💎 Купить Premium":
        m = types.ReplyKeyboardMarkup(resize_keyboard=True)
        for period, price in PREMIUM.items():
            m.add(f"{period} — {price} грн")
        m.add("↩️ Назад")
        bot.send_message(uid, "Выбери Premium:", reply_markup=m)

    elif text in [f"{p} — {v} грн" for p, v in PREMIUM.items()]:
        period = text.split(" — ")[0]
        states[uid] = {
            "step": "premium_username",
            "kind": "Premium",
            "amount": period,
            "price": PREMIUM[period]
        }
        bot.send_message(uid, "Отправь @username получателя Premium:")

    elif data and data.get("step") == "premium_username":
        username = text.lstrip("@")
        ask_payment(message, "Premium " + data["amount"], username, data["price"])

    elif text == "💎 Купить TON":
        states[uid] = {"step": "ton_amount"}
        bot.send_message(uid, "Сколько гривен хочешь потратить на TON?")

    elif text == "🧮 Калькулятор":
        rate = get_rate()
        if rate:
            bot.send_message(
                uid,
                f"🧮 Курс TON сейчас:\n1 TON = {rate:.2f} грн\n\n"
                f"1000 грн ≈ {1000 / rate:.4f} TON"
            )
        else:
            bot.send_message(uid, "Не удалось получить курс. Попробуй позже.")

    elif text == "💰 Продать Stars":
        states[uid] = {"step": "sell_amount"}
        bot.send_message(uid, "Сколько Stars хочешь продать?")

    elif text == "⭐ Отзывы":
        bot.send_message(uid, "Отзывы публикуются в @Qoriion_Shop.")

    elif text == "🆘 Поддержка":
        bot.send_message(uid, f"Поддержка: {SUPPORT}")

    elif text == "↩️ Назад":
        states.pop(uid, None)
        bot.send_message(uid, "Главное меню:", reply_markup=main_menu())

    else:
        bot.send_message(uid, "Выбери раздел кнопками меню.", reply_markup=main_menu())


@app.route("/", methods=["GET"])
def home():
    return "Qoriion Shop is running!", 200


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        update = telebot.types.Update.de_json(request.get_json(force=True))
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        app.logger.exception("Webhook error")
        return "Error", 500


bot.set_webhook(url=f"{WEBHOOK_URL}/webhook")
logging.info("Qoriion Shop webhook configured")
    

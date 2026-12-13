

import os
import telebot
from flask import Flask, request

TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBHOOK_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")

if not WEBHOOK_URL:
    raise RuntimeError("RENDER_EXTERNAL_URL is missing")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)


@app.route("/")
def home():
    return "Qoriion Shop is running!"


@app.route("/webhook", methods=["POST"])
def webhook():
    try:
        update = telebot.types.Update.de_json(
            request.get_data().decode("utf-8")
        )
        bot.process_new_updates([update])
        return "OK", 200
    except Exception:
        app.logger.exception("Webhook error")
        return "Error", 500


@bot.message_handler(commands=["start"])
def start(message):
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⭐ Купить Stars", "💎 Купить Premium")
    markup.add("👤 Профиль", "📦 Мои покупки")
    markup.add("⭐ Отзывы", "🆘 Поддержка")

    bot.send_message(
        message.chat.id,
        "Добро пожаловать в Qoriion Shop! 👋\n\nВыбери раздел:",
        reply_markup=markup
    )


@bot.message_handler(func=lambda message: True)
def menu(message):
    answers = {
        "⭐ Купить Stars": "⭐ Каталог Stars скоро появится!",
        "💎 Купить Premium": "💎 Каталог Premium скоро появится!",
        "👤 Профиль": "👤 Твой профиль",
        "📦 Мои покупки": "📦 Покупок пока нет.",
        "⭐ Отзывы": "⭐ Отзывы: @qoriion",
        "🆘 Поддержка": "🆘 Поддержка: @qoriion"
    }

    bot.send_message(
        message.chat.id,
        answers.get(message.text, "Выбери раздел.")
    )


bot.set_webhook(url=f"{WEBHOOK_URL}/webhook")

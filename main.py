import os
import telebot
from flask import Flask

TOKEN = os.getenv("BOT_TOKEN")
bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

@app.route("/")
def home():
    return "Qoriion Shop is running!"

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
    bot.send_message(message.chat.id, answers.get(message.text, "Выбери раздел."))

bot.remove_webhook()
bot.infinity_polling()

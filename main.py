
import os
import telebot

bot = telebot.TeleBot(os.getenv("BOT_TOKEN"))

@bot.message_handler(commands=["start"])
def start(message):
    markup = telebot.types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("⭐ Купить Stars", "💎 Купить Premium")
    markup.add("👤 Профиль", "📦 Мои покупки")
    markup.add("⭐ Отзывы", "🆘 Поддержка")

    bot.send_message(
        message.chat.id,
        "Добро пожаловать в Qoriion Shop!\n\nВыбери нужный раздел 👇",
        reply_markup=markup
    )

@bot.message_handler(func=lambda message: True)
def menu(message):
    if message.text == "⭐ Купить Stars":
        bot.send_message(message.chat.id, "⭐ Каталог Stars скоро появится!")
    elif message.text == "💎 Купить Premium":
        bot.send_message(message.chat.id, "💎 Каталог Premium скоро появится!")
    elif message.text == "👤 Профиль":
        bot.send_message(message.chat.id, "👤 Твой профиль Qoriion Shop")
    elif message.text == "📦 Мои покупки":
        bot.send_message(message.chat.id, "📦 У тебя пока нет покупок.")
    elif message.text == "⭐ Отзывы":
        bot.send_message(message.chat.id, "⭐ Наши отзывы: @qoriion")
    elif message.text == "🆘 Поддержка":
        bot.send_message(message.chat.id, "🆘 Напиши администратору: @qoriion")


bot.infinity_polling()

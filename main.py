import logging
import datetime
import json
import os
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Updater, CommandHandler, CallbackQueryHandler, MessageHandler, Filters
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN environment secret is not set")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

data_file = 'data.json'
chat_data = {}

def load_data():
    global chat_data
    if os.path.exists(data_file):
        with open(data_file, 'r') as f:
            chat_data = json.load(f)

def save_data():
    with open(data_file, 'w') as f:
        json.dump(chat_data, f)

load_data()

def days_left(date_str):
    if not date_str:
        return None
    demob = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
    return (demob - datetime.date.today()).days

def progress_bar(date_str):
    if not date_str:
        return "❌ Дата не установлена"
    days = days_left(date_str)
    if days <= 0:
        return "🎉 ДЕМБЕЛЬ!" if days == 0 else f"✅ Дембель был {abs(days)} дней назад"
    total = 365
    passed = total - days
    percent = int((passed / total) * 100)
    bar = '█' * (percent // 5) + '░' * (20 - percent // 5)
    return f"📊 [{bar}] {percent}%\nОсталось: {days} дней"

def get_keyboard(has_date=False):
    keyboard = [
        [InlineKeyboardButton("📅 Установить дату", callback_data='set')],
        [InlineKeyboardButton("📊 Прогресс", callback_data='progress')],
        [InlineKeyboardButton("⏱ Осталось дней", callback_data='days')],
    ]
    if has_date:
        keyboard.append([InlineKeyboardButton("🗑 Сбросить дату", callback_data='reset')])
    return InlineKeyboardMarkup(keyboard)

def start(update, context):
    chat_id = str(update.effective_chat.id)
    if chat_id not in chat_data:
        chat_data[chat_id] = {'date': None, 'notified': []}
        save_data()
    has_date = chat_data[chat_id].get('date') is not None
    update.message.reply_text(
        "👋 Привет! Я считаю дни до дембеля!",
        reply_markup=get_keyboard(has_date)
    )

def button_click(update, context):
    query = update.callback_query
    query.answer()
    chat_id = str(update.effective_chat.id)

    if query.data == 'set':
        query.edit_message_text(
            "📅 Введи дату: ГГГГ-ММ-ДД\nНапример: 2027-07-05",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Назад", callback_data='back')]
            ])
        )
        context.user_data['waiting_date'] = True
    elif query.data == 'progress':
        if not chat_data[chat_id].get('date'):
            query.edit_message_text("⚠️ Сначала установи дату!")
            return
        query.edit_message_text(progress_bar(chat_data[chat_id]['date']), reply_markup=get_keyboard(True))
    elif query.data == 'days':
        if not chat_data[chat_id].get('date'):
            query.edit_message_text("⚠️ Сначала установи дату!")
            return
        days = days_left(chat_data[chat_id]['date'])
        query.edit_message_text(f"⏱ Осталось {days} дней!", reply_markup=get_keyboard(True))
    elif query.data == 'reset':
        chat_data[chat_id]['date'] = None
        chat_data[chat_id]['notified'] = []
        save_data()
        query.edit_message_text("🗑 Дата сброшена", reply_markup=get_keyboard(False))
    elif query.data == 'back':
        has_date = chat_data[chat_id].get('date') is not None
        query.edit_message_text("Главное меню", reply_markup=get_keyboard(has_date))

def handle_text(update, context):
    if not context.user_data.get('waiting_date'):
        return
    chat_id = str(update.effective_chat.id)
    text = update.message.text.strip()
    try:
        datetime.datetime.strptime(text, '%Y-%m-%d')
        chat_data[chat_id]['date'] = text
        chat_data[chat_id]['notified'] = []
        save_data()
        context.user_data['waiting_date'] = False
        update.message.reply_text(f"✅ Дата установлена: {text}", reply_markup=get_keyboard(True))
    except Exception:
        update.message.reply_text("❌ Неверный формат! Пиши: 2027-07-05")

def check_notifications():
    for chat_id, data in chat_data.items():
        if not data.get('date'):
            continue
        days = days_left(data['date'])
        if days in [100, 50, 30, 10, 3, 1, 0] and days not in data.get('notified', []):
            try:
                from telegram import Bot
                bot = Bot(token=TOKEN)
                text = "🎉 СЕГОДНЯ ДЕМБЕЛЬ!" if days == 0 else f"🔔 До дембеля {days} дней!"
                bot.send_message(chat_id=int(chat_id), text=text)
                data['notified'].append(days)
                save_data()
            except Exception:
                pass

def main():
    updater = Updater(TOKEN)
    dp = updater.dispatcher
    dp.add_handler(CommandHandler("start", start))
    dp.add_handler(CallbackQueryHandler(button_click))
    dp.add_handler(MessageHandler(Filters.text & ~Filters.command, handle_text))

    scheduler = BackgroundScheduler()
    scheduler.add_job(check_notifications, CronTrigger(hour=9, minute=0))
    scheduler.start()

    logger.info("Бот запущен!")
    updater.start_polling()
    updater.idle()

if __name__ == '__main__':
    main()

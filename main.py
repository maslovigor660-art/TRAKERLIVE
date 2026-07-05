import logging
import datetime
import json
import os
import tempfile
import threading
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.ext import Updater, CommandHandler, CallbackQueryHandler, MessageHandler, Filters
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN environment secret is not set")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

data_file = 'data.json'
chat_data = {}
data_lock = threading.Lock()

# Milestones (days remaining) that trigger a notification
MILESTONES = [365, 300, 200, 100, 50, 30, 10, 3, 1, 0]


def load_data():
    global chat_data
    if os.path.exists(data_file):
        with open(data_file, 'r') as f:
            chat_data = json.load(f)


def save_data():
    """Atomic write to avoid file corruption on crash."""
    dir_name = os.path.dirname(os.path.abspath(data_file))
    tmp_fd, tmp_path = tempfile.mkstemp(dir=dir_name)
    try:
        with os.fdopen(tmp_fd, 'w') as f:
            json.dump(chat_data, f)
        os.replace(tmp_path, data_file)
    except Exception:
        os.unlink(tmp_path)
        raise


load_data()


def days_left(date_str):
    if not date_str:
        return None
    demob = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
    return (demob - datetime.date.today()).days


def progress_bar(date_str, start_date_str=None):
    """
    Show progress from service start date to demobilization date.
    If start_date_str is unknown, fall back to showing days remaining only.
    """
    if not date_str:
        return "❌ Дата не установлена"
    days = days_left(date_str)
    if days is None:
        return "❌ Дата не установлена"
    if days == 0:
        return "🎉 ДЕМБЕЛЬ!"
    if days < 0:
        return f"✅ Дембель был {abs(days)} дней назад"

    if start_date_str:
        try:
            start = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
            demob = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
            total = (demob - start).days
            if total > 0:
                passed = total - days
                percent = max(0, min(100, int((passed / total) * 100)))
                filled = percent // 5
                bar = '█' * filled + '░' * (20 - filled)
                return f"📊 [{bar}] {percent}%\nОсталось: {days} дней"
        except Exception:
            pass

    # Fallback: show remaining days without a percentage bar
    return f"⏳ Осталось: {days} дней до дембеля"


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
    chat_type = update.effective_chat.type

    # Если это канал
    if chat_type == 'channel':
        update.message.reply_text(
            "👋 Привет, канал! Я бот для отсчета дней до дембеля!\n\n"
            "Нажми кнопку ниже, чтобы установить дату:",
            reply_markup=get_keyboard(False)
        )
        return

    with data_lock:
        if chat_id not in chat_data:
            chat_data[chat_id] = {'date': None, 'start_date': None, 'notified': []}
            save_data()
        has_date = chat_data[chat_id].get('date') is not None
    update.message.reply_text(
        "👋 Привет! Я считаю дни до дембеля!\n\n"
        "Установи дату дембеля, и я буду отправлять уведомления на ключевых отметках.",
        reply_markup=get_keyboard(has_date)
    )


def button_click(update, context):
    query = update.callback_query
    query.answer()
    chat_id = str(update.effective_chat.id)

    with data_lock:
        entry = chat_data.get(chat_id, {})
        date_str = entry.get('date')
        start_date_str = entry.get('start_date')

    if query.data == 'set':
        query.edit_message_text(
            "📅 Введи дату дембеля: ГГГГ-ММ-ДД\nНапример: 2027-07-05",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Назад", callback_data='back')]
            ])
        )
        context.user_data['waiting_date'] = 'demob'
    elif query.data == 'progress':
        if not date_str:
            query.edit_message_text("⚠️ Сначала установи дату!", reply_markup=get_keyboard(False))
            return
        query.edit_message_text(progress_bar(date_str, start_date_str), reply_markup=get_keyboard(True))
    elif query.data == 'days':
        if not date_str:
            query.edit_message_text("⚠️ Сначала установи дату!", reply_markup=get_keyboard(False))
            return
        days = days_left(date_str)
        query.edit_message_text(f"⏱ Осталось {days} дней!", reply_markup=get_keyboard(True))
    elif query.data == 'reset':
        with data_lock:
            chat_data[chat_id]['date'] = None
            chat_data[chat_id]['start_date'] = None
            chat_data[chat_id]['notified'] = []
            save_data()
        query.edit_message_text("🗑 Дата сброшена", reply_markup=get_keyboard(False))
    elif query.data == 'back':
        with data_lock:
            has_date = chat_data.get(chat_id, {}).get('date') is not None
        query.edit_message_text("Главное меню", reply_markup=get_keyboard(has_date))


def handle_text(update, context):
    waiting = context.user_data.get('waiting_date')
    if not waiting:
        return
    chat_id = str(update.effective_chat.id)
    text = update.message.text.strip()
    try:
        parsed = datetime.datetime.strptime(text, '%Y-%m-%d').date()
        if parsed <= datetime.date.today():
            update.message.reply_text("❌ Дата должна быть в будущем! Пиши: 2027-07-05")
            return
        with data_lock:
            if chat_id not in chat_data:
                chat_data[chat_id] = {'date': None, 'start_date': None, 'notified': []}
            if waiting == 'demob':
                # Record service start as today if not already set
                if not chat_data[chat_id].get('start_date'):
                    chat_data[chat_id]['start_date'] = datetime.date.today().strftime('%Y-%m-%d')
                chat_data[chat_id]['date'] = text
                chat_data[chat_id]['notified'] = []
            save_data()
        context.user_data['waiting_date'] = None
        update.message.reply_text(f"✅ Дата дембеля установлена: {text}", reply_markup=get_keyboard(True))
    except ValueError:
        update.message.reply_text("❌ Неверный формат! Пиши: 2027-07-05")


def check_notifications():
    """Called daily at 09:00 UTC. Sends milestone notifications."""
    with data_lock:
        snapshot = {cid: dict(d) for cid, d in chat_data.items()}

    bot = Bot(token=TOKEN)
    for chat_id, data in snapshot.items():
        if not data.get('date'):
            continue
        days = days_left(data['date'])
        if days is None:
            continue
        # Notify at milestone or if we just passed one (days <= milestone and not yet notified)
        for milestone in MILESTONES:
            if days <= milestone and milestone not in data.get('notified', []):
                try:
                    msg = "🎉 СЕГОДНЯ ДЕМБЕЛЬ!" if days == 0 else f"🔔 До дембеля осталось {days} дней!"
                    bot.send_message(chat_id=int(chat_id), text=msg)
                    with data_lock:
                        chat_data[chat_id].setdefault('notified', []).append(milestone)
                        save_data()
                    logger.info("Milestone notification sent to %s: %d days", chat_id, milestone)
                except Exception as e:
                    logger.warning("Failed to send notification to %s: %s", chat_id, e)


def main():
    updater = Updater(TOKEN)
    dp = updater.dispatcher
    dp.add_handler(CommandHandler("start", start))
    dp.add_handler(CallbackQueryHandler(button_click))
    dp.add_handler(MessageHandler(Filters.text & ~Filters.command, handle_text))

    scheduler = BackgroundScheduler()
    scheduler.add_job(check_notifications, CronTrigger(hour=9, minute=0, timezone=pytz.utc))
    scheduler.start()

    logger.info("Бот запущен!")
    updater.start_polling()
    updater.idle()


if __name__ == '__main__':
    main()

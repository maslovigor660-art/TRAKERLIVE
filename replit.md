# Дембель Бот / Demob Countdown Bot

Telegram бот на Python, который считает дни до дембеля и отправляет уведомления на ключевых отметках.

## Что умеет

- Установка даты дембеля командой `/start`
- Отображение оставшихся дней (`⏱ Осталось дней`)
- Прогресс-бар от даты призыва до дембеля (`📊 Прогресс`)
- Ежедневные уведомления в 09:00 UTC при достижении отметок: 365, 300, 200, 100, 50, 30, 10, 3, 1, 0 дней
- Сброс даты

## Запуск

Workflow: **Start application** → `python main.py`

## Секреты

| Переменная | Описание |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Токен бота от @BotFather |

## Структура

- `main.py` — весь код бота
- `data.json` — данные пользователей (создаётся автоматически)

## Зависимости

- `python-telegram-bot==13.15` (sync API)
- `APScheduler==3.6.3`
- Python 3.11 (3.13 несовместим с `imghdr` из telegram v13)

## User preferences

- Token must always come from the `TELEGRAM_BOT_TOKEN` environment secret, never hardcoded.

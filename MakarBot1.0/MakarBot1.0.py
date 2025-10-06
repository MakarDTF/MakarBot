import asyncio
import logging
import re
from datetime import datetime, timedelta
from telethon import TelegramClient, events
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.enums import ParseMode

# ==== Логирование ====
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

# ==== Конфиг ====
api_id = 1234567                 # Ваш api_id из https://my.telegram.org
api_hash = "your_api_hash"       # Ваш api_hash
session_name = "monitor_session"

BOT_TOKEN = "ВАШ_ТОКЕН_БОТА"     # токен бота от BotFather
USER_ID = 123456789              # ID пользователя, которому бот шлёт уведомления

client = TelegramClient(session_name, api_id, api_hash)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ==== Функция определения даты ====
def extract_date_from_text(text: str) -> datetime | None:
    """Пытается определить дату окончания розыгрыша из текста."""
    today = datetime.now()

    # 1️⃣ Простые случаи
    if "послезавтра" in text:
        return today + timedelta(days=2)
    if "завтра" in text:
        return today + timedelta(days=1)
    if "сегодня" in text:
        return today

    # 2️⃣ Через X дней
    match = re.search(r"через\s+(\d+)\s*(дн|дня|дней)", text)
    if match:
        return today + timedelta(days=int(match.group(1)))

    # 3️⃣ До числа и месяца
    match = re.search(r"до\s+(\d{1,2})\s*(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)", text)
    if match:
        day = int(match.group(1))
        month_name = match.group(2)
        months = {
            "январ": 1, "феврал": 2, "март": 3, "апрел": 4,
            "ма": 5, "июн": 6, "июл": 7, "август": 8,
            "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12
        }
        month = months.get(month_name, today.month)
        year = today.year + (month < today.month)
        try:
            return datetime(year, month, day)
        except ValueError:
            return None

    # 4️⃣ Дни недели
    weekdays = {
        "понедельник": 0, "вторник": 1, "сред": 2,
        "четверг": 3, "пятниц": 4, "суббот": 5, "воскресень": 6
    }
    for w, idx in weekdays.items():
        if w in text:
            today_idx = today.weekday()
            delta = (idx - today_idx) % 7 or 7
            return today + timedelta(days=delta)

    return None


# ==== Основной обработчик Telethon ====
@client.on(events.NewMessage())
async def handler(event):
    if event.is_channel and event.message:
        try:
            chat = await event.get_chat()
            logger.info(f"Новое сообщение в канале: {chat.title} (ID: {event.chat_id})")
        except Exception as e:
            logger.warning(f"Не удалось получить информацию о чате {event.chat_id}: {e}")
            chat = None

        text = (event.message.message or "").lower()
        buttons = event.message.reply_markup

        # Ключевые слова
        keywords = ["розыгрыш", "разыгрыва", "участву", "конкурс"]
        excluded_phrases = ["чтобы писать в чат"]
        time_keywords = [
            "сегодня", "завтра",
            "понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресень",
            "январ", "феврал", "март", "апрел", "май", "мая", "июн", "июл",
            "август", "сентябр", "октябр", "ноябр", "декабр"
        ]

        if (
            any(word in text for word in keywords)
            and not any(bad in text for bad in excluded_phrases)
            and buttons
        ):
            # Определяем временные слова
            found_times = [w for w in time_keywords if w in text]
            time_note = ", ".join(found_times[:3]) if found_times else None

            # Определяем предполагаемую дату
            date_guess = extract_date_from_text(text)
            date_str = None
            if date_guess:
                days_left = (date_guess.date() - datetime.now().date()).days
                if days_left > 0:
                    date_str = f"{date_guess.strftime('%Y-%m-%d')} (через {days_left} дн.)"
                elif days_left == 0:
                    date_str = f"{date_guess.strftime('%Y-%m-%d')} (сегодня)"
                else:
                    date_str = f"{date_guess.strftime('%Y-%m-%d')} (уже прошло)"

            # ==== Формирование ссылки ====
            try:
                entity = await client.get_entity(event.chat_id)
                if getattr(entity, "username", None):
                    post_url = f"https://t.me/{entity.username}/{event.id}"
                else:
                    post_url = f"https://t.me/c/{abs(event.chat_id)}/{event.id}"
            except Exception as e:
                logger.error(f"Ошибка получения entity для канала {event.chat_id}: {e}")
                post_url = None

            # ==== Клавиатура ====
            keyboard = (
                types.InlineKeyboardMarkup(
                    inline_keyboard=[
                        [types.InlineKeyboardButton(text="🎉 ТЫК ТЫК", url=post_url)]
                    ]
                )
                if post_url
                else None
            )

            # ==== Формирование текста ====
            msg_text = (
                f"🔔 Найден пост с розыгрышем в канале <b>{chat.title if chat else event.chat_id}</b>\n\n"
                f"{event.message.message[:500]}...\n\n"
            )
            if post_url:
                msg_text += f"🔗 <a href=\"{post_url}\">Ссылка на пост</a>\n"
            if time_note:
                msg_text += f"\n🗓 Найдена временная привязка: <b>{time_note}</b>"
            if date_str:
                msg_text += f"\n⏰ Предполагаемая дата окончания: <b>{date_str}</b>"

            # ==== Отправка ====
            await bot.send_message(
                USER_ID,
                msg_text,
                reply_markup=keyboard,
                parse_mode=ParseMode.HTML
            )

            logger.info(f"Отправлено сообщение пользователю {USER_ID} — {post_url or 'без ссылки'}")


# ==== Команда /start ====
@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    await message.answer("✅ Бот запущен и слушает каналы.", parse_mode=ParseMode.HTML)
    logger.info(f"Пользователь {message.from_user.id} запустил /start")


# ==== Основной запуск ====
async def main():
    await client.start()
    logger.info("Telethon клиент запущен")

    async with bot:
        try:
            await asyncio.gather(
                dp.start_polling(bot),
                client.run_until_disconnected()
            )
        except Exception as e:
            logger.exception(f"Критическая ошибка: {e}")

if __name__ == "__main__":
    asyncio.run(main())
import os
import threading
from pathlib import Path

import vk_api
from dotenv import load_dotenv
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
from vk_api.utils import get_random_id

from database import (init_daily_db, get_patient_by_vk, request_link,
                      set_reminders, DB_FILE, survey_timezone)
from medical_survey import SurveyEngine
from vk_adapter import handle_survey_message

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env", override=True)
TOKEN = os.getenv("VK_TOKEN", "").strip()
GROUP_ID = os.getenv("VK_GROUP_ID", "").strip()
if not TOKEN or not GROUP_ID.isdecimal():
    raise SystemExit("Укажите VK_TOKEN и числовой VK_GROUP_ID в файле .env")

init_daily_db()
# Ветвящийся медицинский опросник с сохранением каждого ответа в SQLite.
survey_engine = SurveyEngine(DB_FILE, timezone=str(survey_timezone()))

vk_session = vk_api.VkApi(token=TOKEN)
vk = vk_session.get_api()
longpoll = VkBotLongPoll(vk_session, int(GROUP_ID))

start_keyboard = VkKeyboard(one_time=False)
start_keyboard.add_button("Начать опрос", color=VkKeyboardColor.PRIMARY)
start_keyboard.add_line()
start_keyboard.add_button("Включить напоминания", color=VkKeyboardColor.POSITIVE)
start_keyboard.add_button("Выключить напоминания", color=VkKeyboardColor.NEGATIVE)
START_KEYBOARD = start_keyboard.get_keyboard()
EMPTY_KEYBOARD = VkKeyboard.get_empty_keyboard()


def send(user_id, message, keyboard_json):
    vk.messages.send(
        user_id=user_id,
        random_id=get_random_id(),
        message=message,
        keyboard=keyboard_json,
    )


def register_with_code(user_id, token):
    state = request_link(user_id, token)
    if state == "pending":
        send(user_id, "Запрос на подключение принят. Сотрудник должен подтвердить его в программе. После подтверждения нажмите «Начать опрос».", START_KEYBOARD)
    elif state == "expired":
        send(user_id, "Срок действия кода истёк. Попросите сотрудника создать новый код.", EMPTY_KEYBOARD)
    elif state == "already_linked":
        send(user_id, "Аккаунт уже привязан. Для исправления обратитесь к сотруднику.", START_KEYBOARD)
    elif state == "claimed":
        send(user_id, "Этот код уже ожидает подтверждения для другого аккаунта. Попросите новый код.", EMPTY_KEYBOARD)
    else:
        send(user_id, "Код не найден или уже использован. Попросите новый код.", EMPTY_KEYBOARD)


def handle_message(user_id, message):
    msg = message if isinstance(message, dict) else dict(message)
    text = str(msg.get("text") or "").strip()
    command = text.casefold()
    ref = str(msg.get("ref") or "").strip()

    # Параметр ref может приходить при старте диалога из QR-ссылки.
    if ref.startswith("reg_"):
        register_with_code(user_id, ref)
        return
    # Запасной способ: пользователь вручную вводит КОД <токен>.
    if command.startswith("код "):
        register_with_code(user_id, text[4:].strip())
        return

    patient = get_patient_by_vk(user_id)
    if patient is None:
        send(user_id, "Аккаунт ещё не подключён. Откройте персональный QR-код или отправьте команду «КОД ваш_код».", EMPTY_KEYBOARD)
        return

    if command == "включить напоминания":
        set_reminders(user_id, True)
        send(user_id, "Ежедневные напоминания включены. Отправка по расписанию сервера. Чтобы отменить, нажмите «Выключить напоминания».", START_KEYBOARD)
        return

    if command == "выключить напоминания":
        set_reminders(user_id, False)
        send(user_id, "Напоминания отключены. Опрос по-прежнему можно запустить вручную.", START_KEYBOARD)
        return

    # Все последующие ответы обрабатывает ветвящийся опросник.
    # Проверка регистрации и команд напоминаний остаётся выше.
    start_commands = ("начать", "старт", "начать опрос", "пройти опрос")
    survey_text = "Начать опрос" if command in start_commands else text
    if handle_survey_message(survey_engine, user_id, survey_text, get_patient_by_vk, vk):
        return

    send(user_id, "Чтобы пройти опрос, нажмите «Начать опрос».", START_KEYBOARD)


if __name__ == "__main__":
    if os.getenv("ENABLE_DAILY_REMINDERS", "0") == "1":
        from daily_reminders import scheduler_loop
        threading.Thread(target=scheduler_loop, daemon=True).start()
    print("Бот запущен. Для остановки нажмите Ctrl+C.")
    for event in longpoll.listen():
        if event.type != VkBotEventType.MESSAGE_NEW or not event.from_user:
            continue
        msg = event.message
        if not msg or msg.get("out"):
            continue
        user_id = int(msg["from_id"])
        handle_message(user_id, msg)

import argparse
import hashlib
import os
import time
from datetime import datetime
from pathlib import Path

import vk_api
from dotenv import load_dotenv

from database import (
    init_daily_db, list_due_reminders, claim_reminder,
    finish_reminder, survey_timezone, survey_today, DB_FILE
)
from medical_survey import SurveyEngine

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=True)


def reminder_time():
    value = os.getenv("SURVEY_REMINDER_TIME", "08:00")
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError as exc:
        raise ValueError("SURVEY_REMINDER_TIME должен иметь формат HH:MM, например 08:00") from exc
    return parsed.hour, parsed.minute


def stable_random_id(vk_id, day):
    """Одинаковый random_id для одного получателя и дня (защита от дублей VK)."""
    raw = f"survey-reminder:{vk_id}:{day}".encode("utf-8")
    return int.from_bytes(hashlib.blake2s(raw, digest_size=4).digest(), "big") % (2**31 - 1) + 1


def send_due_reminders():
    token = os.getenv("VK_TOKEN", "").strip()
    if not token:
        raise RuntimeError("VK_TOKEN отсутствует в .env")
    init_daily_db()
    SurveyEngine(DB_FILE, timezone=str(survey_timezone()))  # Проверка/создание таблиц нового опросника.
    to_send = list_due_reminders()
    if not to_send:
        print("Нет пациентов, ожидающих сегодняшнего напоминания.")
        return 0

    vk = vk_api.VkApi(token=token).get_api()
    sent = 0
    day = survey_today().isoformat()
    for row in to_send:
        patient_id, vk_id = row["patient_id"], row["vk_user_id"]
        if not claim_reminder(patient_id):
            continue
        try:
            vk.messages.send(
                user_id=vk_id,
                random_id=stable_random_id(vk_id, day),
                message=("Доброе утро! Приглашаем пройти сегодняшний опрос. "
                         "Для начала нажмите «Начать опрос». "
                         "От напоминаний можно отказаться командой «Выключить напоминания»."),
            )
        except Exception as exc:
            finish_reminder(patient_id, False, str(exc))
            print(f"Не удалось отправить VK ID {vk_id}: {exc}")
        else:
            finish_reminder(patient_id, True)
            sent += 1
            print(f"Отправлено приглашение VK ID {vk_id}")
        time.sleep(0.4)  # Малый прототип; не отправляем слишком быстро.
    return sent


def scheduler_loop():
    """Срабатывает после указанного времени один раз в день на подключённом ПК."""
    hour, minute = reminder_time()
    tz = survey_timezone()
    print(f"Планировщик включён: ежедневно с {hour:02d}:{minute:02d} ({tz})")
    while True:
        now = datetime.now(tz)
        if (now.hour, now.minute) >= (hour, minute):
            try:
                send_due_reminders()
            except Exception as exc:
                print(f"Ошибка планировщика: {exc}")
        time.sleep(60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Тестовая отправка приглашений VK")
    parser.add_argument("--now", action="store_true", help="проверить рассылку прямо сейчас")
    args = parser.parse_args()
    if not args.now:
        parser.error("Для проверки используйте команду: python daily_reminders.py --now")
    print(f"Отправлено: {send_due_reminders()}")

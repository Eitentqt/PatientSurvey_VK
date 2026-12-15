import os
from pathlib import Path

import qrcode
from dotenv import load_dotenv
from database import BASE_DIR, init_db, make_invite

load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)
GROUP_ID = os.getenv("VK_GROUP_ID", "").strip()
if not GROUP_ID.isdecimal():
    raise SystemExit("Укажите числовой VK_GROUP_ID в файле .env")

init_db()
try:
    patient_id = int(input("Введите PatientId пациента: ").strip())
    code = make_invite(patient_id, minutes=30)
except ValueError as exc:
    raise SystemExit(f"Ошибка: {exc}")

# VK может передать ref при старте диалога, но на некоторых клиентах
# потребуется ручная отправка кода. Предусмотрены оба пути.
url = f"https://vk.com/write-{GROUP_ID}?ref=reg_{code}"
qr_dir = BASE_DIR / "qr_codes"
qr_dir.mkdir(exist_ok=True)
qr_path = qr_dir / f"patient_{patient_id}.png"
qrcode.make(url).save(qr_path)

print("\nСсылка для QR:", url)
print("Код на случай ручного ввода:", code)
print("Файл QR:", qr_path)
print("Код действителен 30 минут и требует подтверждения сотрудником.")
print("Если QR открыл чат, но код не передался, попросите отправить «КОД " + code + "».")

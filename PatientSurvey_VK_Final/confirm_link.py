from datetime import datetime, timezone
from database import get_pending, confirm_link, init_db

init_db()
requests = get_pending()
if not requests:
    print("Ожидающих подтверждения заявок нет.")
    raise SystemExit(0)

print("Заявки на привязку:")
for r in requests:
    exp = datetime.fromisoformat(r["expires_at"])
    label = "ИСТЁК" if exp <= datetime.now(timezone.utc) else "АКТИВЕН"
    print(f"Заявка №{r['request_id']}: PatientId={r['patient_id']}, "
          f"ФИО={r['full_name']}, VK ID={r['requested_vk_user_id']} | {label}")

try:
    request_id = int(input("Номер заявки для подтверждения (0 — выход): "))
except ValueError:
    raise SystemExit("Укажите числовой номер заявки")
if request_id == 0:
    raise SystemExit(0)

selected = next((r for r in requests if r["request_id"] == request_id), None)
if selected is None:
    raise SystemExit("Такой заявки нет")

print("ВНИМАНИЕ: подтвердите только после проверки личности пациента вне VK.")
answer = input(f"Связать {selected['full_name']} с VK ID {selected['requested_vk_user_id']}? Введите ДА: ").strip()
if answer != "ДА":
    raise SystemExit("Отменено")

result = confirm_link(request_id)
print("Результат:", {
    "linked": "Привязка сохранена",
    "expired": "Время действия кода закончилось, создайте новый",
    "already_linked": "Пациент или VK ID уже привязаны",
    "not_pending": "Заявка больше не ожидает подтверждения",
}.get(result, result))

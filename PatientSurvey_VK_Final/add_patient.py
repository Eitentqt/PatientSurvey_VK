from database import add_patient, init_db

init_db()
name = input("Введите тестовое ФИО: ").strip()
try:
    patient_id = add_patient(name)
except ValueError as exc:
    print("Ошибка:", exc)
else:
    print(f"Пациент добавлен, PatientId = {patient_id}")

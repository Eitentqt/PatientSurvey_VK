from database import DB_FILE, connect, init_daily_db, survey_timezone
from medical_survey import SurveyEngine

init_daily_db()
engine = SurveyEngine(DB_FILE, timezone=str(survey_timezone()))
with connect() as db:
    patients = db.execute("SELECT id, full_name FROM patients ORDER BY id").fetchall()
for patient in patients:
    for survey in engine.history(patient["id"]):
        print(f"{patient['full_name']} | {survey['survey_date']} | {survey['status']} | "
              f"Срочно врачу: {'да' if survey['urgent'] else 'нет'}")
        print(f"  Выявленные симптомы: {survey['symptom_summary']}")
        for question, answer in survey["answers"].items():
            print(f"  {question}: {answer}")
        for alert in survey["alerts"]:
            print(f"  ! {alert['description']}")

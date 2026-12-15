import base64
import hmac
import io
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import qrcode
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from database import (
    add_patient,
    confirm_link,
    connect,
    get_pending,
    init_daily_db, survey_today, survey_timezone,
    make_invite, DB_FILE,
)
from medical_survey import SurveyEngine, STEPS

ROOT = Path(__file__).resolve().parent
load_dotenv(dotenv_path=ROOT / ".env", override=True)
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()
GROUP_ID = os.getenv("VK_GROUP_ID", "").strip()
if len(ADMIN_API_KEY) < 20:
    raise RuntimeError("Добавьте ADMIN_API_KEY (не меньше 20 символов) в .env")

init_daily_db()
medical_survey = SurveyEngine(DB_FILE, timezone=str(survey_timezone()))
QUESTION_LABELS = {step.key: step.text for step in STEPS}
app = FastAPI(title="PatientSurvey Local API", docs_url=None, redoc_url=None)
api_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)


def require_admin(key: str | None = Security(api_key_header)) -> None:
    if not key or not hmac.compare_digest(key, ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Неверный ключ доступа")


class PatientCreate(BaseModel):
    full_name: str = Field(min_length=3, max_length=150)


@app.get("/health")
def health():
    return {"status": "ok", "mode": "local-demo"}


@app.get("/patients", dependencies=[Depends(require_admin)])
def patients():
    today = survey_today().isoformat()
    with connect() as db:
        rows = db.execute("""
            SELECT p.id, p.full_name, p.vk_user_id, p.linked_at,
                   p.reminders_enabled,
              (SELECT MAX(ms.completed_at) FROM medical_surveys ms
               WHERE ms.patient_id=p.id AND ms.status='completed') AS last_survey_at,
              (SELECT ms.status FROM medical_surveys ms
               WHERE ms.patient_id=p.id AND ms.survey_date=?) AS medical_status_today,
              EXISTS(SELECT 1 FROM medical_surveys ms WHERE ms.patient_id=p.id
                AND ms.survey_date=? AND ms.urgent=1) AS urgent_today
            FROM patients p ORDER BY p.full_name, p.id
        """, (today, today)).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            # SQLite хранит флаг как 0/1; C# System.Boolean ожидает true/false.
            item["reminders_enabled"] = bool(item["reminders_enabled"])
            item["completed_today"] = item["medical_status_today"] == "completed"
            item["urgent_today"] = bool(item["urgent_today"])
            if row["vk_user_id"] is None:
                item["today_status"] = "Не подключён"
            elif item["urgent_today"]:
                item["today_status"] = "Срочно врачу"
            elif item["completed_today"]:
                item["today_status"] = "Пройден"
            elif item["medical_status_today"] == "in_progress":
                item["today_status"] = "В процессе"
            else:
                item["today_status"] = "Нет ответа"
            results.append(item)
        return results


@app.get("/dashboard/today", dependencies=[Depends(require_admin)])
def today_summary():
    items = patients()
    return {
        "date": survey_today().isoformat(),
        "timezone": str(survey_timezone()),
        "total": len(items),
        "completed": sum(p["today_status"] == "Пройден" for p in items),
        "no_answer": sum(p["today_status"] == "Нет ответа" for p in items),
        "not_linked": sum(p["today_status"] == "Не подключён" for p in items),
        "urgent": sum(p["urgent_today"] for p in items),
        "in_progress": sum(p["today_status"] == "В процессе" for p in items),
    }


@app.post("/patients", status_code=201, dependencies=[Depends(require_admin)])
def create_patient(payload: PatientCreate):
    try:
        patient_id = add_patient(payload.full_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": patient_id}


@app.post("/patients/{patient_id}/invite", dependencies=[Depends(require_admin)])
def invite(patient_id: int):
    if not GROUP_ID.isdecimal():
        raise HTTPException(status_code=500, detail="VK_GROUP_ID не задан в .env")
    try:
        code = make_invite(patient_id, minutes=30)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    url = f"https://vk.com/write-{GROUP_ID}?ref=reg_{code}"
    buffer = io.BytesIO()
    qrcode.make(url).save(buffer, format="PNG")
    # Код доступен только авторизованной программе врача и не пишется в базу в открытом виде.
    return {
        "patient_id": patient_id,
        "code": code,
        "url": url,
        "expires_in_minutes": 30,
        "qr_png_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
    }


@app.get("/registrations/pending", dependencies=[Depends(require_admin)])
def pending_registrations():
    now = datetime.now(timezone.utc)
    result = []
    for r in get_pending():
        item = dict(r)
        item["is_expired"] = datetime.fromisoformat(item["expires_at"]) <= now
        result.append(item)
    return result


@app.post("/registrations/{request_id}/confirm", dependencies=[Depends(require_admin)])
def approve_registration(request_id: int):
    result = confirm_link(request_id)
    if result != "linked":
        explanations = {
            "expired": "Срок действия кода истёк — создайте новый",
            "already_linked": "Пациент или VK ID уже привязаны",
            "not_pending": "Заявка не найдена или больше не ожидает подтверждения",
        }
        raise HTTPException(status_code=409, detail=explanations.get(result, result))
    return {"status": "linked"}


@app.get("/patients/{patient_id}/medical-surveys", dependencies=[Depends(require_admin)])
def patient_medical_surveys(patient_id: int):
    """Только защищённый маршрут; возвращает и незавершённые опросы с тревогами."""
    with connect() as db:
        if db.execute("SELECT 1 FROM patients WHERE id=?", (patient_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Пациент не найден")
    entries = medical_survey.history(patient_id)
    for entry in entries:
        entry["answer_items"] = [
            {"question": step.text, "answer": entry["answers"][step.key]}
            for step in STEPS if step.key in entry["answers"]
        ]
    return entries



if __name__ == "__main__":
    import uvicorn
    # Не заменять 127.0.0.1 на 0.0.0.0 для тестового проекта.
    uvicorn.run(app, host="127.0.0.1", port=8000)

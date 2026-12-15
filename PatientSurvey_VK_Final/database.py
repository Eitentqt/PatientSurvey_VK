import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "data" / "surveys.db"


def now_utc():
    return datetime.now(timezone.utc)


def connect(db_file=DB_FILE):
    db_file = Path(db_file)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_file, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(db_file=DB_FILE):
    with connect(db_file) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                vk_user_id INTEGER UNIQUE,
                linked_at TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS registration_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL REFERENCES patients(id),
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('new','requested','used','expired','revoked')),
                requested_vk_user_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)


def add_patient(full_name, db_file=DB_FILE):
    full_name = " ".join(full_name.split())
    if not (3 <= len(full_name) <= 150):
        raise ValueError("Укажите ФИО длиной от 3 до 150 символов")
    with connect(db_file) as db:
        cur = db.execute("INSERT INTO patients (full_name) VALUES (?)", (full_name,))
        return cur.lastrowid


def get_patient_by_vk(vk_id, db_file=DB_FILE):
    with connect(db_file) as db:
        return db.execute("SELECT * FROM patients WHERE vk_user_id = ?", (vk_id,)).fetchone()


def make_invite(patient_id, minutes=30, db_file=DB_FILE):
    if not (1 <= minutes <= 1440):
        raise ValueError("Срок должен быть от 1 до 1440 минут")
    token = secrets.token_urlsafe(18)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = now_utc()
    with connect(db_file) as db:
        patient = db.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
        if not patient:
            raise ValueError("Пациент не найден")
        if patient["vk_user_id"] is not None:
            raise ValueError("Аккаунт VK уже привязан к этому пациенту")
        db.execute("UPDATE registration_tokens SET status = 'revoked' WHERE patient_id = ? AND status IN ('new','requested')", (patient_id,))
        db.execute("""
            INSERT INTO registration_tokens (patient_id, token_hash, expires_at, status, created_at)
            VALUES (?, ?, ?, 'new', ?)
        """, (patient_id, token_hash, (now + timedelta(minutes=minutes)).isoformat(timespec="seconds"), now.isoformat(timespec="seconds")))
    return token


def request_link(vk_id, token, db_file=DB_FILE):
    token = token.strip()
    if token.lower().startswith("reg_"):
        token = token[4:]
    if not token:
        return "invalid"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connect(db_file) as db:
        record = db.execute("""
            SELECT t.*, p.vk_user_id AS current_vk_id
            FROM registration_tokens t
            JOIN patients p ON p.id = t.patient_id
            WHERE t.token_hash = ?
        """, (token_hash,)).fetchone()
        if not record:
            return "invalid"
        if record["status"] in ("used", "expired", "revoked"):
            return "invalid"
        if datetime.fromisoformat(record["expires_at"]) <= now_utc():
            db.execute("UPDATE registration_tokens SET status = 'expired' WHERE id = ?", (record["id"],))
            return "expired"
        if record["current_vk_id"] is not None:
            return "already_linked"
        other = db.execute("SELECT id FROM patients WHERE vk_user_id = ?", (vk_id,)).fetchone()
        if other:
            return "already_linked"
        if record["status"] == "requested":
            return "pending" if record["requested_vk_user_id"] == vk_id else "claimed"
        db.execute("""
            UPDATE registration_tokens SET status='requested', requested_vk_user_id=?
            WHERE id=? AND status='new'
        """, (vk_id, record["id"]))
        return "pending"


def get_pending(db_file=DB_FILE):
    with connect(db_file) as db:
        return db.execute("""
            SELECT t.id AS request_id, t.expires_at, t.requested_vk_user_id,
                   p.id AS patient_id, p.full_name
            FROM registration_tokens t
            JOIN patients p ON p.id = t.patient_id
            WHERE t.status='requested'
            ORDER BY t.id
        """).fetchall()


def confirm_link(request_id, db_file=DB_FILE):
    with connect(db_file) as db:
        db.execute("BEGIN IMMEDIATE")
        rec = db.execute("""
            SELECT t.*, p.vk_user_id AS current_vk_id FROM registration_tokens t
            JOIN patients p ON p.id=t.patient_id
            WHERE t.id=?
        """, (request_id,)).fetchone()
        if not rec or rec["status"] != "requested" or rec["requested_vk_user_id"] is None:
            return "not_pending"
        if datetime.fromisoformat(rec["expires_at"]) <= now_utc():
            db.execute("UPDATE registration_tokens SET status='expired' WHERE id=?", (request_id,))
            return "expired"
        if rec["current_vk_id"] is not None:
            return "already_linked"
        try:
            result = db.execute("""
                UPDATE patients SET vk_user_id=?, linked_at=?
                WHERE id=? AND vk_user_id IS NULL
            """, (rec["requested_vk_user_id"], now_utc().isoformat(timespec="seconds"), rec["patient_id"]))
            if result.rowcount != 1:
                return "already_linked"
        except sqlite3.IntegrityError:
            return "already_linked"
        db.execute("UPDATE registration_tokens SET status='used' WHERE id=?", (request_id,))
        return "linked"


# Функции календарных дат и ежедневных напоминаний
import os
from zoneinfo import ZoneInfo


def survey_timezone():
    """Часовой пояс опросов. В Windows пакет tzdata устанавливается через pip."""
    return ZoneInfo(os.getenv("SURVEY_TIMEZONE", "Europe/Moscow"))


def survey_today(now=None):
    now = now or now_utc()
    return now.astimezone(survey_timezone()).date()



def init_daily_db(db_file=DB_FILE):
    """Дополняет существующую базу, не удаляя сведения о пациентах и анкеты."""
    init_db(db_file)
    with connect(db_file) as db:
        columns = {r["name"] for r in db.execute("PRAGMA table_info(patients)")}
        if "reminders_enabled" not in columns:
            db.execute("ALTER TABLE patients ADD COLUMN reminders_enabled INTEGER NOT NULL DEFAULT 0")
        db.execute("""
            CREATE TABLE IF NOT EXISTS reminder_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL REFERENCES patients(id),
                survey_date TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('sending','sent','failed')),
                attempted_at TEXT NOT NULL,
                error_message TEXT,
                UNIQUE(patient_id, survey_date)
            )
        """)
    # Создание таблиц медицинского опросника в новой или ранее созданной базе.
    from medical_survey import SurveyEngine
    SurveyEngine(db_file, timezone=str(survey_timezone()))


def set_reminders(vk_id, enabled, db_file=DB_FILE):
    with connect(db_file) as db:
        result = db.execute(
            "UPDATE patients SET reminders_enabled = ? WHERE vk_user_id = ?",
            (int(bool(enabled)), vk_id),
        )
        return result.rowcount == 1


def list_due_reminders(db_file=DB_FILE):
    """Не шлём тем, кто не подключён, не согласился или уже завершил опрос."""
    today = survey_today().isoformat()
    with connect(db_file) as db:
        return [dict(r) for r in db.execute("""
            SELECT p.id AS patient_id, p.vk_user_id FROM patients p
            WHERE p.vk_user_id IS NOT NULL AND p.reminders_enabled = 1
              AND NOT EXISTS (
                SELECT 1 FROM medical_surveys ms
                WHERE ms.patient_id=p.id AND ms.survey_date=? AND ms.status='completed'
              )
              AND NOT EXISTS (
                SELECT 1 FROM reminder_log l
                WHERE l.patient_id = p.id AND l.survey_date = ?
              )
            ORDER BY p.id
        """, (today, today)).fetchall()]


def claim_reminder(patient_id, db_file=DB_FILE):
    """Защита от параллельных запусков и повторных отправок."""
    today = survey_today().isoformat()
    with connect(db_file) as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("""
            SELECT p.vk_user_id FROM patients p
            WHERE p.id = ? AND p.vk_user_id IS NOT NULL AND p.reminders_enabled=1
              AND NOT EXISTS (
                SELECT 1 FROM medical_surveys ms
                WHERE ms.patient_id=p.id AND ms.survey_date=? AND ms.status='completed'
              )
        """, (patient_id, today)).fetchone()
        if current is None:
            return False
        result = db.execute("""
            INSERT OR IGNORE INTO reminder_log
              (patient_id, survey_date, status, attempted_at)
            VALUES (?, ?, 'sending', ?)
        """, (patient_id, today, now_utc().isoformat(timespec="seconds")))
        return result.rowcount == 1


def finish_reminder(patient_id, succeeded, error="", db_file=DB_FILE):
    with connect(db_file) as db:
        db.execute("""
            UPDATE reminder_log SET status = ?, error_message = ?
            WHERE patient_id=? AND survey_date=? AND status='sending'
        """, ('sent' if succeeded else 'failed', str(error)[:240] if error else None,
              patient_id, survey_today().isoformat()))

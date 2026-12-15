from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class BotMessage:
    text: str
    buttons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Step:
    key: str
    text: str
    kind: str = "yesno"
    choices: tuple[str, ...] = ()
    when: Callable[[dict[str, str]], bool] = lambda _: True


def yes(key: str) -> Callable[[dict[str, str]], bool]:
    return lambda answers: answers.get(key) == "Да"


def other(answers: dict[str, str]) -> bool:
    return answers.get("other_changes") == "Да"


def other_and(key: str) -> Callable[[dict[str, str]], bool]:
    return lambda answers: other(answers) and answers.get(key) == "Да"


STEPS: tuple[Step, ...] = (
    Step("cough", "Кашель сегодня есть?"),
    Step("cough_type", "Какой кашель?", "choice", ("Сухой", "С мокротой"), yes("cough")),
    Step("weakness", "Слабость сегодня есть?"),
    Step("weakness_score", "Оцените слабость по шкале от 0 до 10 (0 — нет, 10 — крайне выражена).", "score", when=yes("weakness")),
    Step("weakness_cannot_stand", "Из-за слабости вы не можете встать?", when=yes("weakness")),
    Step("temperature_group", "Какая температура сегодня?", "choice", ("До 37,0", "37,0 и выше")),
    Step("temperature_exact", "Если знаете точную температуру, введите число, например 37,4. Иначе нажмите «Пропустить».", "temperature", ("Пропустить",)),
    Step("other_changes", "Есть ли сегодня другие изменения состояния здоровья?"),
    Step("nausea", "Тошнота есть?", when=other),
    Step("vomiting", "Рвота была?", when=other),
    Step("vomiting_count", "Сколько раз за сутки была рвота?", "count", when=other_and("vomiting")),
    Step("vomiting_repeated", "Рвота была многократной?", when=other_and("vomiting")),
    Step("diarrhea", "Жидкий стул был?", when=other),
    Step("diarrhea_count", "Сколько раз за сутки был жидкий стул?", "count", when=other_and("diarrhea")),
    Step("headache", "Болит голова?", when=other),
    Step("headache_score", "Оцените головную боль по шкале от 0 до 10.", "score", when=other_and("headache")),
    Step("abdominal_pain", "Болит живот?", when=other),
    Step("abdominal_pain_score", "Оцените боль в животе по шкале от 0 до 10.", "score", when=other_and("abdominal_pain")),
    Step("joint_pain", "Болят суставы?", when=other),
    Step("joint_pain_score", "Оцените боль в суставах по шкале от 0 до 10.", "score", when=other_and("joint_pain")),
    Step("heart_pain", "Есть боль в области сердца?", when=other),
    Step("heart_pain_score", "Оцените боль в области сердца по шкале от 0 до 10.", "score", when=other_and("heart_pain")),
    Step("heart_pain_severe", "Боль в области сердца сильная?", when=other_and("heart_pain")),
    Step("palpitations", "Было сердцебиение или перебои в работе сердца?", when=other),
    Step("palpitations_irregular", "Были перебои в работе сердца?", when=other_and("palpitations")),
    Step("palpitations_frequency", "Как часто возникали сердцебиение или перебои?", "text", when=other_and("palpitations")),
    Step("palpitations_duration", "Как долго продолжались (укажите длительность)?", "text", when=other_and("palpitations")),
    Step("rash", "Сыпь есть?", when=other),
    Step("rash_location", "Где появилась сыпь?", "text", when=other_and("rash")),
    Step("itch", "Зуд есть?", when=other),
    Step("itch_score", "Оцените зуд по шкале от 0 до 10.", "score", when=other_and("itch")),
    Step("jaundice", "Есть пожелтение кожи или белков глаз?", when=other),
    Step("vision", "Есть снижение зрения или искажение цветов?", when=other),
    Step("hearing", "Есть снижение слуха или шум в ушах?", when=other),
    Step("seizures", "Судороги были?", when=other),
    Step("seizures_count", "Сколько раз были судороги?", "count", when=other_and("seizures")),
    Step("seizures_duration", "Сколько длились судороги?", "text", when=other_and("seizures")),
    Step("mental", "Были спутанность, бред, галлюцинации, выраженная депрессия или раздражительность?", when=other),
    Step("mental_danger", "Были спутанность, бред или галлюцинации?", when=other_and("mental")),
    Step("mental_other", "Были выраженная депрессия или раздражительность?", when=other_and("mental")),
    Step("edema", "Отеки есть?", when=other),
    Step("edema_location", "Где появились отеки?", "text", when=other_and("edema")),
    Step("stool_color", "Изменился цвет стула?", when=other),
    Step("stool_color_detail", "Какой стал цвет стула?", "text", when=other_and("stool_color")),
)


# Порог температуры 38,5 °C добавлен по замечанию медицинского работника.
# Это правило оповещения (не медицинский диагноз); порог должен быть согласован
# ответственным специалистом до использования с настоящими пациентами.
HIGH_TEMPERATURE_THRESHOLD = Decimal("38.5")


def temperature_value(answers: dict[str, str]) -> Decimal | None:
    """Точное измеренное значение, если пациент указал его вместо «Пропустить»."""
    raw = answers.get("temperature_exact", "").strip().replace(",", ".")
    if not raw or raw == "Не указана":
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def temperature_is_urgent(answers: dict[str, str]) -> bool:
    value = temperature_value(answers)
    return value is not None and value >= HIGH_TEMPERATURE_THRESHOLD


def reported_symptoms(answers: dict[str, str]) -> list[str]:
    """Краткое отображение только подтверждённых признаков, без ответов «Нет».

    Результат отражает ответы пациента, а не клинический диагноз.
    Для незавершённых анкет выводятся только уже полученные положительные ответы.
    """
    symptoms: list[str] = []

    def add(key: str, label: str, details: str | None = None) -> None:
        if answers.get(key) != "Да":
            return
        detail = (details or "").strip()
        symptoms.append(f"{label} ({detail})" if detail else label)

    def value(key: str, suffix: str = "") -> str:
        raw = answers.get(key, "").strip()
        return f"{raw}{suffix}" if raw else ""

    add("cough", "Кашель", value("cough_type").lower())
    weakness_details = value("weakness_score", "/10")
    if answers.get("weakness_cannot_stand") == "Да":
        weakness_details = ", ".join(part for part in (weakness_details, "не может встать") if part)
    add("weakness", "Слабость", weakness_details)

    temperature = temperature_value(answers)
    if temperature is not None and temperature >= Decimal("37"):
        symptoms.append(f"Температура {str(temperature).replace('.', ',')} °C")
    elif temperature is None and answers.get("temperature_group") == "37,0 и выше":
        symptoms.append("Температура 37,0 °C и выше (точное значение не указано)")

    add("nausea", "Тошнота")
    add("vomiting", "Многократная рвота" if answers.get("vomiting_repeated") == "Да" else "Рвота",
        value("vomiting_count", " р./сут"))
    add("diarrhea", "Диарея", value("diarrhea_count", " р./сут"))
    add("headache", "Головная боль", value("headache_score", "/10"))
    add("abdominal_pain", "Боль в животе", value("abdominal_pain_score", "/10"))
    add("joint_pain", "Боль в суставах", value("joint_pain_score", "/10"))
    add("heart_pain", "Сильная боль в области сердца" if answers.get("heart_pain_severe") == "Да"
        else "Боль в области сердца", value("heart_pain_score", "/10"))
    add("palpitations", "Перебои в работе сердца" if answers.get("palpitations_irregular") == "Да" else "Сердцебиение")
    add("rash", "Сыпь", value("rash_location"))
    add("itch", "Зуд", value("itch_score", "/10"))
    add("jaundice", "Желтушность кожи или глаз")
    add("vision", "Изменения зрения или цветоощущения")
    add("hearing", "Снижение слуха или шум в ушах")
    add("seizures", "Судороги", value("seizures_count", " р./сут"))
    if answers.get("mental") == "Да":
        if answers.get("mental_danger") == "Да":
            symptoms.append("Спутанность, бред или галлюцинации")
        elif answers.get("mental_other") == "Да":
            symptoms.append("Изменения настроения или поведения")
        else:
            symptoms.append("Изменения психического состояния")
    add("edema", "Отёки", value("edema_location"))
    add("stool_color", "Изменение цвета стула", value("stool_color_detail"))
    return symptoms


# Данные документа не определяют числовых порогов «сильной боли» и
# «многократной рвоты», поэтому используются отдельные уточняющие вопросы.
RED_FLAGS: tuple[tuple[str, str, Callable[[dict[str, str]], bool]], ...] = (
    ("high_temperature", "Температура 38,5 °C и выше", temperature_is_urgent),
    ("seizures", "Судороги", yes("seizures")),
    ("jaundice", "Желтушность кожи или глаз", yes("jaundice")),
    ("vision", "Снижение зрения или изменение цветоощущения", yes("vision")),
    ("hearing", "Снижение слуха или шум в ушах", yes("hearing")),
    ("repeated_vomiting", "Многократная рвота", yes("vomiting_repeated")),
    ("severe_heart_pain", "Сильная боль в области сердца", yes("heart_pain_severe")),
    ("irregular_heartbeat", "Перебои в работе сердца", yes("palpitations_irregular")),
    ("rash_itch_edema", "Одновременное наличие сыпи, зуда и отеков", lambda a: all(a.get(k) == "Да" for k in ("rash", "itch", "edema"))),
    ("mental_danger", "Спутанность, бред или галлюцинации", yes("mental_danger")),
    ("unable_to_stand", "Выраженная слабость с невозможностью встать", yes("weakness_cannot_stand")),
)


class SurveyEngine:
    def __init__(self, db_path: str | Path, timezone: str = "Europe/Moscow", now: Callable[[], datetime] | None = None):
        self.db_path = str(db_path)
        self.timezone = ZoneInfo(timezone)
        self.now = now or (lambda: datetime.now(self.timezone))
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize_database()

    @contextmanager
    def _connection(self):
        """Открывает соединение, подтверждает изменения и гарантирует закрытие."""
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 15000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize_database(self) -> None:
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS medical_surveys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    patient_id INTEGER NOT NULL,
                    survey_date TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'in_progress',
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    urgent INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(patient_id, survey_date),
                    FOREIGN KEY(patient_id) REFERENCES patients(id)
                );
                CREATE TABLE IF NOT EXISTS medical_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    survey_id INTEGER NOT NULL,
                    question_key TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    answered_at TEXT NOT NULL,
                    UNIQUE(survey_id, question_key),
                    FOREIGN KEY(survey_id) REFERENCES medical_surveys(id)
                );
                CREATE TABLE IF NOT EXISTS medical_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    survey_id INTEGER NOT NULL,
                    alert_key TEXT NOT NULL,
                    description TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(survey_id, alert_key),
                    FOREIGN KEY(survey_id) REFERENCES medical_surveys(id)
                );
                CREATE INDEX IF NOT EXISTS idx_medical_surveys_patient_date
                    ON medical_surveys(patient_id, survey_date);
                CREATE INDEX IF NOT EXISTS idx_medical_alerts_survey
                    ON medical_alerts(survey_id);
            """)
            # Идемпотентная актуализация уже сохранённых анкет: если до обновления
            # была отмечена температура от 38,5 °C, регистрируем новый тревожный
            # признак без перезаписи ответов и без повторных предупреждений в VK.
            previous_temperatures = db.execute("""
                SELECT a.survey_id, a.answer, a.answered_at
                FROM medical_answers a
                WHERE a.question_key='temperature_exact'
            """).fetchall()
            for previous in previous_temperatures:
                if temperature_is_urgent({"temperature_exact": previous["answer"]}):
                    db.execute("""
                        INSERT OR IGNORE INTO medical_alerts
                            (survey_id, alert_key, description, created_at)
                        VALUES (?, 'high_temperature', 'Температура 38,5 °C и выше', ?)
                    """, (previous["survey_id"], previous["answered_at"]))
            db.execute("""
                UPDATE medical_surveys SET urgent=1
                WHERE urgent=0 AND EXISTS (
                    SELECT 1 FROM medical_alerts a WHERE a.survey_id=medical_surveys.id
                )
            """)

    def _timestamp(self) -> str:
        return self.now().astimezone(self.timezone).isoformat(timespec="seconds")

    def _today(self) -> str:
        return self.now().astimezone(self.timezone).date().isoformat()

    def _get_survey(self, db: sqlite3.Connection, patient_id: int) -> sqlite3.Row | None:
        return db.execute(
            "SELECT * FROM medical_surveys WHERE patient_id=? AND survey_date=?",
            (patient_id, self._today()),
        ).fetchone()

    @staticmethod
    def _answers(db: sqlite3.Connection, survey_id: int) -> dict[str, str]:
        rows = db.execute(
            "SELECT question_key, answer FROM medical_answers WHERE survey_id=?", (survey_id,)
        ).fetchall()
        return {r["question_key"]: r["answer"] for r in rows}

    @staticmethod
    def _next_step(answers: dict[str, str]) -> Step | None:
        for step in STEPS:
            if step.when(answers) and step.key not in answers:
                return step
        return None

    @staticmethod
    def _question_message(step: Step) -> BotMessage:
        if step.kind == "yesno":
            buttons = ("Да", "Нет")
        elif step.kind in {"choice", "temperature"}:
            buttons = step.choices
        else:
            buttons = ()
        return BotMessage(step.text, buttons)

    def start(self, patient_id: int) -> list[BotMessage]:
        with self._connection() as db:
            exists = db.execute("SELECT 1 FROM patients WHERE id=?", (patient_id,)).fetchone()
            if not exists:
                return [BotMessage("Пациент не зарегистрирован. Обратитесь к медицинскому работнику.")]
            survey = self._get_survey(db, patient_id)
            if survey is None:
                db.execute(
                    "INSERT INTO medical_surveys(patient_id,survey_date,started_at) VALUES (?,?,?)",
                    (patient_id, self._today(), self._timestamp()),
                )
                survey = self._get_survey(db, patient_id)
                intro = [BotMessage("Начинаем ежедневный опрос. Сначала вопросы о кашле, слабости и температуре, затем — о других изменениях самочувствия.")]
            else:
                intro = []
            if survey["status"] == "completed":
                return [BotMessage("Опрос за сегодня уже завершён. Спасибо!")]
            step = self._next_step(self._answers(db, survey["id"]))
            return intro + ([self._question_message(step)] if step else [])

    def has_active(self, patient_id: int) -> bool:
        with self._connection() as db:
            survey = self._get_survey(db, patient_id)
            return bool(survey and survey["status"] == "in_progress")

    @staticmethod
    def _check_input(step: Step, raw: str, known: dict[str, str]) -> tuple[str | None, str | None]:
        value = raw.strip()
        if step.kind == "yesno":
            normalized = value.casefold()
            if normalized in ("да", "есть", "yes"):
                return "Да", None
            if normalized in ("нет", "no"):
                return "Нет", None
            return None, "Выберите кнопку «Да» или «Нет»."
        if step.kind == "choice":
            for choice in step.choices:
                if choice.casefold() == value.casefold():
                    return choice, None
            return None, "Выберите один из предложенных вариантов."
        if step.kind == "score":
            if re.fullmatch(r"(?:10|[0-9])", value):
                return value, None
            return None, "Введите целое число от 0 до 10."
        if step.kind == "count":
            if re.fullmatch(r"[1-9][0-9]*", value) and len(value) <= 5:
                return str(int(value)), None
            return None, "Введите положительное целое число (сколько раз за сутки)."
        if step.kind == "temperature":
            if value.casefold() == "пропустить":
                return "Не указана", None
            try:
                number = Decimal(value.replace(",", "."))
            except InvalidOperation:
                return None, "Введите температуру числом, например 37,4, или нажмите «Пропустить»."
            if not number.is_finite() or not (Decimal("30") <= number <= Decimal("45")):
                return None, "Укажите температуру от 30,0 до 45,0 или нажмите «Пропустить»."
            group = known.get("temperature_group")
            if group == "До 37,0" and number >= 37:
                return None, "Ранее выбрано «До 37,0». Уточните температуру или начните опрос заново."
            if group == "37,0 и выше" and number < 37:
                return None, "Ранее выбрано «37,0 и выше». Уточните температуру или начните опрос заново."
            return str(number).replace(".", ","), None
        if step.kind == "text":
            if 1 <= len(value) <= 300:
                return value, None
            return None, "Введите краткий ответ (от 1 до 300 символов)."
        return None, "Неизвестный тип ответа."

    def reply(self, patient_id: int, user_text: str) -> list[BotMessage]:
        with self._connection() as db:
            survey = self._get_survey(db, patient_id)
            if not survey:
                return [BotMessage("Опрос не начат. Нажмите «Начать опрос».")]
            if survey["status"] == "completed":
                return [BotMessage("Опрос за сегодня уже завершён.")]
            answers = self._answers(db, survey["id"])
            step = self._next_step(answers)
            if not step:
                return [BotMessage("Опрос уже заполнен. Нажмите «Начать опрос» для проверки статуса.")]
            value, error = self._check_input(step, user_text, answers)
            if error:
                return [BotMessage(error), self._question_message(step)]
            db.execute(
                "INSERT INTO medical_answers(survey_id,question_key,answer,answered_at) VALUES (?,?,?,?)",
                (survey["id"], step.key, value, self._timestamp()),
            )
            answers[step.key] = value
            output: list[BotMessage] = []
            for flag_key, description, condition in RED_FLAGS:
                if condition(answers):
                    cur = db.execute(
                        "INSERT OR IGNORE INTO medical_alerts(survey_id,alert_key,description,created_at) VALUES (?,?,?,?)",
                        (survey["id"], flag_key, description, self._timestamp()),
                    )
                    if cur.rowcount:
                        db.execute("UPDATE medical_surveys SET urgent=1 WHERE id=?", (survey["id"],))
                        output.append(BotMessage(
                            "⚠️ СРОЧНО СООБЩИТЕ ВРАЧУ.\n"
                            f"Отмечено: {description}.\n"
                            "Не откладывайте обращение к врачу. Если состояние угрожает жизни — обратитесь за экстренной помощью.\n"
                            "Важно: это предупреждение не означает, что врач уже получил отдельное уведомление."
                        ))
            next_step = self._next_step(answers)
            if next_step:
                output.append(self._question_message(next_step))
            else:
                db.execute(
                    "UPDATE medical_surveys SET status='completed', completed_at=? WHERE id=?",
                    (self._timestamp(), survey["id"]),
                )
                output.append(BotMessage("Опрос завершён. Ответы сохранены. Спасибо!"))
                if db.execute("SELECT urgent FROM medical_surveys WHERE id=?", (survey["id"],)).fetchone()[0]:
                    output.append(BotMessage("⚠️ В ваших ответах есть признаки, требующие срочного сообщения врачу. Обязательно свяжитесь с ним, если ещё не сделали этого."))
            return output

    def history(self, patient_id: int) -> list[dict]:
        """Для вызова из УЖЕ защищённого серверного маршрута FastAPI."""
        with self._connection() as db:
            result = []
            rows = db.execute(
                "SELECT id, survey_date, status, started_at, completed_at, urgent "
                "FROM medical_surveys WHERE patient_id=? ORDER BY survey_date DESC", (patient_id,)
            ).fetchall()
            for survey in rows:
                alerts = db.execute(
                    "SELECT description, created_at FROM medical_alerts WHERE survey_id=? ORDER BY created_at",
                    (survey["id"],),
                ).fetchall()
                answers = self._answers(db, survey["id"])
                symptoms = reported_symptoms(answers)
                result.append({
                    "survey_date": survey["survey_date"],
                    "status": survey["status"],
                    "started_at": survey["started_at"],
                    "completed_at": survey["completed_at"],
                    "urgent": bool(survey["urgent"]),
                    "answers": answers,
                    "symptoms": symptoms,
                    "symptom_summary": ", ".join(symptoms) if symptoms else "—",
                    "alerts": [dict(a) for a in alerts],
                })
            return result


def create_engine(db_path: str | None = None) -> SurveyEngine:
    return SurveyEngine(
        db_path or os.environ.get("SURVEY_DB_PATH", "data/surveys.db"),
        os.environ.get("SURVEY_TIMEZONE", "Europe/Moscow"),
    )

import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from medical_survey import SurveyEngine


class MedicalSurveyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "test.db"
        db = sqlite3.connect(self.path)
        try:
            db.execute("CREATE TABLE patients(id INTEGER PRIMARY KEY, full_name TEXT, vk_user_id INTEGER)")
            db.execute("INSERT INTO patients(id, full_name, vk_user_id) VALUES(1, 'Тест', 123)")
            db.commit()
        finally:
            db.close()
        self.tz = ZoneInfo("Europe/Samara")
        self.engine = SurveyEngine(self.path, now=lambda: datetime(2026, 12, 9, 8, 30, tzinfo=self.tz))

    def answer(self, step_key, value):
        with self.engine._connection() as db:
            survey = self.engine._get_survey(db, 1)
            step = self.engine._next_step(self.engine._answers(db, survey["id"]))
            self.assertEqual(step.key, step_key)
        return self.engine.reply(1, value)

    def test_short_path_no_other_changes_and_duplicate(self):
        self.engine.start(1)
        self.answer("cough", "Нет")
        self.answer("weakness", "Нет")
        self.answer("temperature_group", "До 37,0")
        self.answer("temperature_exact", "Пропустить")
        end = self.answer("other_changes", "Нет")
        self.assertIn("завершён", end[-1].text)
        self.assertFalse(self.engine.has_active(1))
        self.assertEqual(len(self.engine.history(1)), 1)
        self.assertEqual(self.engine.start(1)[0].text, "Опрос за сегодня уже завершён. Спасибо!")

    def test_weakness_alert_is_immediate_and_persisted(self):
        self.engine.start(1)
        self.answer("cough", "Нет")
        self.answer("weakness", "Да")
        self.answer("weakness_score", "10")
        out = self.answer("weakness_cannot_stand", "Да")
        self.assertIn("СРОЧНО СООБЩИТЕ ВРАЧУ", out[0].text)
        self.assertTrue(self.engine.history(1)[0]["urgent"])
        self.assertEqual(self.engine.history(1)[0]["status"], "in_progress")

    def test_repeated_vomiting_alert(self):
        self.engine.start(1)
        for key, value in [
            ("cough", "Нет"), ("weakness", "Нет"),
            ("temperature_group", "37,0 и выше"), ("temperature_exact", "38,2"),
            ("other_changes", "Да"), ("nausea", "Нет"), ("vomiting", "Да"),
            ("vomiting_count", "3"),
        ]:
            self.answer(key, value)
        msg = self.answer("vomiting_repeated", "Да")
        self.assertIn("СРОЧНО", msg[0].text)
        self.assertEqual(self.engine.history(1)[0]["alerts"][0]["description"], "Многократная рвота")

    def test_validation_does_not_skip_question(self):
        self.engine.start(1)
        self.answer("cough", "Да")
        response = self.answer("cough_type", "123")
        self.assertIn("Выберите", response[0].text)
        self.answer("cough_type", "Сухой")
        self.answer("weakness", "Нет")
        self.answer("temperature_group", "До 37,0")
        result = self.answer("temperature_exact", "38,5")
        self.assertIn("Ранее выбрано", result[0].text)
        self.answer("temperature_exact", "36,6")
        self.assertTrue(self.engine.has_active(1))

    def test_restart_resume(self):
        self.engine.start(1)
        self.answer("cough", "Да")
        again = SurveyEngine(self.path, now=self.engine.now).start(1)
        self.assertEqual(again[-1].text, "Какой кашель?")

    def test_rash_itch_edema_combination(self):
        self.engine.start(1)
        choices = {
            "cough":"Нет", "weakness":"Нет", "temperature_group":"До 37,0",
            "temperature_exact":"Пропустить", "other_changes":"Да",
            "rash":"Да", "rash_location":"руки", "itch":"Да", "itch_score":"5",
            "edema":"Да", "edema_location":"кисти",
        }
        while self.engine.has_active(1):
            with self.engine._connection() as db:
                survey = self.engine._get_survey(db, 1)
                step = self.engine._next_step(self.engine._answers(db, survey["id"]))
            value = choices.get(step.key)
            if value is None:
                value = "Нет" if step.kind == "yesno" else "1"
            messages = self.engine.reply(1, value)
            if step.key == "edema":
                self.assertIn("СРОЧНО", messages[0].text)
        self.assertTrue(self.engine.history(1)[0]["urgent"])


if __name__ == "__main__":
    unittest.main()

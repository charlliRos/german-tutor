"""OSN lines in the parent report (app/report.py: osn_lines, osn_subjects)."""
import json
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest import mock

from app import profile as profile_module, report, telemetry, ui
from app.osn.content import load_subject
from app.profile import Profile

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)
K_ATOMS = ("demo.sel.membran", "demo.sel.osmosis", "demo.mol.massa_molar", "demo.mol.konsep_mol",
           "demo.mol.konsentrasi")
P_ATOM = "demo.sel.transport_aktif"


def session(profile, day: date, minutes: float, subject: str = "demo", mode: str = "lesson") -> None:
    """An osn_session line as the lesson writes it, at local noon of `day`."""
    path = telemetry.telemetry_path(profile)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"v": 1, "type": "osn_session", "at": datetime.combine(day, time(12)).astimezone().isoformat(),
                            "learner": profile.name, "subject": subject, "mode": mode, "minutes": minutes}) + "\n")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.profile = Profile(self.dir / "anna.json", {"name": "Anna"})
        self.subjects = {"demo": load_subject("demo", root=FIXTURES)}

    def lines(self, settings=None) -> str:
        return "\n".join(report.osn_lines(self.profile, self.subjects, today=TODAY, settings=settings or {}))


class OsnLines(Case):
    def test_profile_with_osn_state_prints_the_lines(self):
        self.profile.data["osn"] = {"demo": {
            "atoms": {K_ATOMS[0]: {"box": 3}, K_ATOMS[1]: {"box": 1}},
            "exams": [{"id": f"e{n}", "date": f"2026-11-{20 + n}", "score": s, "max": 20, "per_topic": {},
                       "minutes_used": 30}
                      for n, s in enumerate((2, 10, 15, 13.5))],
            "days": {}, "exam_date": None}}
        session(self.profile, TODAY, 12)
        text = self.lines()
        self.assertIn("OSN", text)
        self.assertIn("1 of 5", text)                       # K atoms learned of all K atoms
        self.assertNotIn("10%", text)                       # only the last 3 exams
        for shown in ("50%", "75%", "68%"):
            self.assertIn(shown, text)
        self.assertIn("13.5/20", text)
        self.assertIn("target 70%", text)
        self.assertIn("12", text)

    def test_profile_without_osn_prints_none(self):
        self.assertEqual(report.osn_lines(self.profile, self.subjects, today=TODAY, settings={}), [])
        self.profile.data["osn"] = {"demo": {"atoms": {}, "exams": [], "days": {}, "exam_date": None}}
        self.assertEqual(report.osn_lines(self.profile, self.subjects, today=TODAY, settings={}), [])

    def test_target_from_settings(self):
        self.profile.data["osn"] = {"demo": {"atoms": {}, "exams": [
            {"id": "e", "date": "2026-12-01", "score": 16, "max": 20, "per_topic": {}, "minutes_used": 30}]}}
        self.assertIn("target 85%", self.lines({"osn_target": 85}))

    def test_learned_is_k_atom_at_box_3_or_more(self):
        self.profile.data["osn"] = {"demo": {"atoms": {
            K_ATOMS[0]: {"box": 3}, K_ATOMS[1]: {"box": 7}, K_ATOMS[2]: {"box": 2}, P_ATOM: {"box": 5},
            "gone.atom": {"box": 6}}}}
        self.assertIn("2 of 5", self.lines())

    def test_minutes_a_day_last_7_days_from_session_records(self):
        self.profile.data["osn"] = {"demo": {"atoms": {K_ATOMS[0]: {"box": 1}}}}
        session(self.profile, TODAY, 10)
        session(self.profile, TODAY, 5.4, mode="exam")
        session(self.profile, TODAY - timedelta(days=2), 21)
        session(self.profile, TODAY - timedelta(days=7), 99)       # 8 days ago with today: left out
        session(self.profile, TODAY, 40, subject="kimia")          # another class
        minutes = report.osn_minutes(self.profile, "demo", TODAY)
        self.assertEqual(len(minutes), 7)
        self.assertEqual([m for _, m in minutes], [0, 0, 0, 0, 21, 0, 15])
        self.assertEqual(minutes[-1][0], TODAY)

    def test_minutes_survive_a_damaged_log(self):
        path = telemetry.telemetry_path(self.profile)
        path.write_text('{"type": "osn_session", "subject": "demo", "at": "bad", "minutes": 3}\n{half', encoding="utf-8")
        session(self.profile, TODAY, "x")
        session(self.profile, TODAY, 4)
        self.assertEqual(report.osn_minutes(self.profile, "demo", TODAY)[-1][1], 4)

    def test_subject_whose_content_does_not_load(self):
        self.profile.data["osn"] = {"demo": {"atoms": {K_ATOMS[0]: {"box": 3}}, "exams": [
            {"id": "e", "date": "2026-12-01", "score": 16, "max": 20, "per_topic": {}, "minutes_used": 30}]}}
        text = "\n".join(report.osn_lines(self.profile, {}, today=TODAY, settings={}))
        self.assertIn("80%", text)                 # exam scores still shown
        self.assertIn("can't be read", text)


class OsnSubjects(unittest.TestCase):
    def test_only_subjects_whose_content_loads(self):
        def fake(name, root=None):
            if name == "kimia":
                raise RuntimeError("broken")
            if name == "fisika":
                return load_subject("missing", root=FIXTURES)  # no syllabus: no atoms
            return load_subject("demo", root=FIXTURES)
        with mock.patch("app.osn.content.load_subject", side_effect=fake):
            subjects = report.osn_subjects(["biologi", "kimia", "fisika"])
        self.assertEqual(list(subjects), ["biologi"])


class InTheReport(unittest.TestCase):
    def run_report(self, osn: dict | None):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(profile_module, "PROFILES_DIR", Path(tmp)):
            kid = Profile.open_or_create("Anna")
            if osn is not None:
                kid.data["osn"] = osn
            kid.save()
            with mock.patch("app.osn.content.load_subject", side_effect=RuntimeError("broken")) as load, \
                    ui.console.capture() as out:
                self.assertEqual(report.run_report("anna"), 0)
            return out.get(), load

    def test_german_only_kid_has_no_osn_lines_and_no_content_loaded(self):
        text, load = self.run_report(None)
        self.assertNotIn("OSN", text)
        load.assert_not_called()

    def test_broken_subject_does_not_crash_the_report(self):
        text, _ = self.run_report({"biologi": {"atoms": {"x": {"box": 3}}, "exams": [
            {"id": "e", "date": "2026-12-01", "score": 16, "max": 20, "per_topic": {}, "minutes_used": 30}]}})
        self.assertIn("OSN", text)
        self.assertIn("80%", text)


if __name__ == "__main__":
    unittest.main()

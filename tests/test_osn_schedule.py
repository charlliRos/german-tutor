"""OSN scheduler (app/osn/schedule.py): which atoms open, how many new a day, what is due, and recording."""
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from app import attempts, srs
from app.answers import ALMOST, CORRECT, WRONG
from app.osn import schedule
from app.osn.content import load_subject
from app.profile import Profile

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "osn"
TODAY = date(2026, 12, 3)

MEMBRAN, OSMOSIS, AKTIF = "demo.sel.membran", "demo.sel.osmosis", "demo.sel.transport_aktif"
MASSA, MOL, KONS = "demo.mol.massa_molar", "demo.mol.konsep_mol", "demo.mol.konsentrasi"
K_ATOMS = (MEMBRAN, OSMOSIS, MASSA, MOL, KONS)


def started(box, due=TODAY):
    return {"box": box, "due": due.isoformat(), "seen": 1, "right": 1, "wrong": 0, "last": "2026-11-30"}


class ProfileCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Profile(Path(tmp.name) / "anna.json", {"name": "anna"})
        self.subj = load_subject("demo", root=FIXTURES)


class StateTest(ProfileCase):
    def test_state_is_created_under_osn_subject(self):
        st = schedule.state(self.profile, "demo")
        self.assertEqual(st, {"atoms": {}, "exam_date": None, "days": {}, "exams": []})
        self.assertIs(self.profile.data["osn"]["demo"], st)
        st["atoms"]["x"] = srs.new_state()
        self.assertIs(schedule.state(self.profile, self.subj), st)  # a Subject works too

    def test_existing_state_is_kept(self):
        self.profile.data["osn"] = {"demo": {"atoms": {"a": {"box": 2}}, "exam_date": "2027-05-01"}}
        st = schedule.state(self.profile, "demo")
        self.assertEqual(st["atoms"], {"a": {"box": 2}})
        self.assertEqual(st["exam_date"], "2027-05-01")
        self.assertEqual(st["days"], {})
        self.assertEqual(st["exams"], [])


class OpenAtomsTest(unittest.TestCase):
    def setUp(self):
        self.subj = load_subject("demo", root=FIXTURES)

    def test_nothing_started_opens_roots_in_syllabus_order(self):
        self.assertEqual(schedule.open_atoms(self.subj, {}), [MEMBRAN, MASSA])

    def test_weight_does_not_beat_syllabus_order(self):
        atoms = {MEMBRAN: started(2), MASSA: started(2)}
        # osmosis (weight 2) is first in the syllabus, so it comes before konsep_mol (weight 3)
        self.assertEqual(schedule.open_atoms(self.subj, atoms), [OSMOSIS, MOL])

    def test_prereq_at_box_1_keeps_atom_closed(self):
        atoms = {MEMBRAN: started(1)}
        self.assertNotIn(OSMOSIS, schedule.open_atoms(self.subj, atoms))
        atoms[MEMBRAN] = started(2)
        self.assertIn(OSMOSIS, schedule.open_atoms(self.subj, atoms))

    def test_p_atom_never_opens_while_a_k_atom_is_not_started(self):
        atoms = {MEMBRAN: started(3), OSMOSIS: started(3)}
        self.assertNotIn(AKTIF, schedule.open_atoms(self.subj, atoms))
        # positive control: every K atom started, the P atom opens
        atoms.update({a: started(3) for a in K_ATOMS})
        self.assertEqual(schedule.open_atoms(self.subj, atoms), [AKTIF])

    def test_started_atoms_are_not_open(self):
        atoms = {a: started(3) for a in K_ATOMS}
        atoms[AKTIF] = started(1)
        self.assertEqual(schedule.open_atoms(self.subj, atoms), [])

    def test_box_zero_counts_as_not_started(self):
        atoms = {MEMBRAN: srs.new_state()}
        self.assertIn(MEMBRAN, schedule.open_atoms(self.subj, atoms))


class NewCapTest(unittest.TestCase):
    def test_spec_example(self):
        self.assertEqual(schedule.new_cap(1000, TODAY + timedelta(days=150), TODAY), 9)

    def test_no_exam_date_is_8(self):
        self.assertEqual(schedule.new_cap(1000, None, TODAY), 8)

    def test_past_or_close_exam_is_12(self):
        self.assertEqual(schedule.new_cap(5, TODAY - timedelta(days=3), TODAY), 12)
        self.assertEqual(schedule.new_cap(5, TODAY + timedelta(days=30), TODAY), 12)
        self.assertEqual(schedule.new_cap(5, TODAY, TODAY), 12)

    def test_clamped_4_to_12(self):
        self.assertEqual(schedule.new_cap(10, TODAY + timedelta(days=200), TODAY), 4)
        self.assertEqual(schedule.new_cap(0, TODAY + timedelta(days=200), TODAY), 4)
        self.assertEqual(schedule.new_cap(5000, TODAY + timedelta(days=31), TODAY), 12)


class AdaptTest(unittest.TestCase):
    def test_none_while_overdue(self):
        self.assertEqual(schedule.adapt(8, [CORRECT] * 20, 3), 0)
        self.assertEqual(schedule.adapt(8, [CORRECT] * 10 + [WRONG] * 10, 2), 6)  # 2 days: not catching up

    def test_fewer_when_reviews_go_badly(self):
        self.assertEqual(schedule.adapt(8, [CORRECT] * 12 + [WRONG] * 8, 0), 6)

    def test_one_more_when_reviews_go_very_well(self):
        self.assertEqual(schedule.adapt(8, [CORRECT] * 24 + [WRONG], 0), 9)

    def test_unchanged_between(self):
        self.assertEqual(schedule.adapt(8, [CORRECT] * 16 + [WRONG] * 4, 0), 8)
        self.assertEqual(schedule.adapt(8, [], 0), 8)

    def test_almost_counts_half(self):
        # 12 right + 4 almost of 20 = 0.7: not below 70 %
        self.assertEqual(schedule.adapt(8, [CORRECT] * 12 + [ALMOST] * 4 + [WRONG] * 4, 0), 8)

    def test_kept_within_4_to_12(self):
        self.assertEqual(schedule.adapt(4, [WRONG] * 20, 0), 4)
        self.assertEqual(schedule.adapt(12, [CORRECT] * 20, 0), 12)

    def test_fewer_than_20_answers_leave_the_cap_unchanged(self):
        self.assertEqual(schedule.adapt(8, [WRONG] * 19, 0), 8)
        self.assertEqual(schedule.adapt(8, [CORRECT] * 19, 0), 8)
        self.assertEqual(schedule.adapt(8, [WRONG] * 19, 3), 0)  # catching up still applies
        self.assertEqual(schedule.adapt(8, [WRONG] * 20, 0), 6)  # positive control at 20


class DueAtomsTest(unittest.TestCase):
    def test_due_today_or_before_most_overdue_first(self):
        atoms = {"a": started(2, TODAY), "b": started(2, TODAY - timedelta(days=5)),
                 "c": started(2, TODAY + timedelta(days=1)), "d": srs.new_state(),
                 "e": started(3, TODAY - timedelta(days=1))}
        self.assertEqual(schedule.due_atoms(atoms, TODAY, random.Random(1)), ["b", "e", "a"])

    def test_same_day_is_shuffled_and_seeded(self):
        atoms = {f"t{n}.a": started(2, TODAY) for n in range(12)}
        atoms["old"] = started(2, TODAY - timedelta(days=2))
        one = schedule.due_atoms(atoms, TODAY, random.Random(7))
        self.assertEqual(one[0], "old")
        self.assertEqual(sorted(one[1:]), sorted(f"t{n}.a" for n in range(12)))
        self.assertEqual(one, schedule.due_atoms(dict(reversed(list(atoms.items()))), TODAY, random.Random(7)))
        self.assertNotEqual(one[1:], sorted(one[1:]))  # shuffled, not alphabetical


class RecordTest(ProfileCase):
    def _item(self, item_id):
        return self.subj.items[item_id]

    def _item_with(self, atom):
        return next(i for i in self.subj.items.values() if i.atoms == [atom])

    def test_applies_result_per_atom_and_logs_one_line_per_call(self):
        item = self._item_with(OSMOSIS)
        schedule.record(self.profile, self.subj, item, {OSMOSIS: CORRECT}, TODAY, "osn.review", "B")
        schedule.record(self.profile, self.subj, item, {OSMOSIS: WRONG}, TODAY + timedelta(days=1),
                        "osn.review", "S")
        st = schedule.state(self.profile, "demo")["atoms"][OSMOSIS]
        self.assertEqual((st["box"], st["seen"], st["right"], st["wrong"]), (1, 2, 1, 1))
        events = [e for e in attempts.read(self.profile) if e["type"] == "attempt"]
        self.assertEqual(len(events), 2)
        e = events[0]
        self.assertEqual(e["competency"], "osn-demo")
        self.assertEqual(e["subcompetency"], item.topic)
        self.assertEqual(e["store"], "osn-demo")
        self.assertEqual(e["schedule"], "result")
        self.assertEqual(e["counted"], CORRECT)
        self.assertEqual(e["item"], item.id)
        self.assertEqual(e["response"], "B")
        self.assertEqual(e["context"], "osn.review")
        self.assertEqual(e["atoms"], {OSMOSIS: CORRECT})

    def test_empty_outcomes_raise_and_log_nothing(self):
        item = self._item_with(OSMOSIS)
        with self.assertRaises(ValueError):
            schedule.record(self.profile, self.subj, item, {}, TODAY, "osn.review", "B")
        self.assertEqual([e for e in attempts.read(self.profile) if e["type"] == "attempt"], [])

    def test_implicit_credit_moves_a_due_prereq(self):
        item = self._item_with(OSMOSIS)
        st = schedule.state(self.profile, "demo")
        st["atoms"][MEMBRAN] = started(2, TODAY + timedelta(days=2))
        before = dict(st["atoms"][MEMBRAN])
        schedule.record(self.profile, self.subj, item, {OSMOSIS: CORRECT}, TODAY, "osn.review", "")
        after = st["atoms"][MEMBRAN]
        self.assertEqual(after["box"], 2)
        self.assertEqual(after["due"], (TODAY + timedelta(days=srs.INTERVALS[3])).isoformat())
        self.assertEqual({k: v for k, v in after.items() if k != "due"}, {k: v for k, v in before.items() if k != "due"})

    def test_no_implicit_credit_when_wrong_or_not_due_soon(self):
        item = self._item_with(OSMOSIS)
        st = schedule.state(self.profile, "demo")
        st["atoms"][MEMBRAN] = started(2, TODAY + timedelta(days=1))
        schedule.record(self.profile, self.subj, item, {OSMOSIS: WRONG}, TODAY, "osn.review", "")
        self.assertEqual(st["atoms"][MEMBRAN]["due"], (TODAY + timedelta(days=1)).isoformat())
        st["atoms"][MEMBRAN] = started(2, TODAY + timedelta(days=4))
        schedule.record(self.profile, self.subj, item, {OSMOSIS: CORRECT}, TODAY, "osn.review", "")
        self.assertEqual(st["atoms"][MEMBRAN]["due"], (TODAY + timedelta(days=4)).isoformat())

    def test_practice_keeps_the_box_on_a_right_answer(self):
        item = self._item_with(OSMOSIS)
        st = schedule.state(self.profile, "demo")
        st["atoms"][OSMOSIS] = started(2, TODAY + timedelta(days=3))
        st["atoms"][MEMBRAN] = started(2, TODAY + timedelta(days=1))
        schedule.record(self.profile, self.subj, item, {OSMOSIS: CORRECT}, TODAY, "osn.exam", "", practice=True)
        self.assertEqual(st["atoms"][OSMOSIS]["box"], 2)
        self.assertEqual(st["atoms"][OSMOSIS]["due"], (TODAY + timedelta(days=3)).isoformat())
        self.assertEqual(st["atoms"][OSMOSIS]["seen"], 2)  # started() has seen 1
        self.assertEqual(st["atoms"][MEMBRAN]["due"], (TODAY + timedelta(days=1)).isoformat())  # no implicit credit
        event = [e for e in attempts.read(self.profile) if e["type"] == "attempt"][-1]
        self.assertEqual(event["schedule"], "practice")
        self.assertEqual(event["counted"], CORRECT)

    def test_practice_miss_drops_the_box_by_one(self):
        item = self._item_with(OSMOSIS)
        st = schedule.state(self.profile, "demo")
        st["atoms"][OSMOSIS] = started(3, TODAY + timedelta(days=3))
        schedule.record(self.profile, self.subj, item, {OSMOSIS: WRONG}, TODAY, "osn.miss", "", practice=True)
        self.assertEqual(st["atoms"][OSMOSIS]["box"], 2)

    def test_rebuild_ignores_osn_lines(self):
        german_day = TODAY
        self.profile.data["vocab"]["w1"] = started(2)
        attempts.start(self.profile)
        item = self._item_with(OSMOSIS)
        for n, outcome in enumerate((CORRECT, WRONG, CORRECT)):
            day = german_day + timedelta(days=n)
            attempts.record(self.profile, day, item="w1", item_version="v", competency="vocabulary.production",
                            subcompetency="daily/x", context="warmup.review", score=attempts.graded(outcome),
                            grader=attempts.GRADER, schedule="result", store="vocab", counted=outcome)
            srs.apply_result(self.profile.data["vocab"]["w1"], outcome, day)
            schedule.record(self.profile, self.subj, item, {OSMOSIS: outcome, MEMBRAN: outcome}, day,
                            "osn.review", "B")
        events = attempts.read(self.profile)
        osn = [e for e in events if e.get("competency") == "osn-demo"]
        german = [e for e in events if e.get("competency") != "osn-demo"]
        self.assertEqual(len(osn), 3)  # positive control: OSN lines are there
        self.assertTrue(attempts.rebuild(german)["vocab"])
        self.assertEqual(attempts.rebuild(events), attempts.rebuild(german))
        self.assertEqual(attempts.rebuild(events)["vocab"], self.profile.data["vocab"])


if __name__ == "__main__":
    unittest.main()

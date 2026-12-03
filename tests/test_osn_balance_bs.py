import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import osn_balance_bs as bal  # noqa: E402


def _item(n, pattern, jawaban=" Jawaban: " + "B S B S"):
    return {"id": f"x.t.a.{n:02d}", "kind": "bs",
            "statements": [{"text": f"s{n}-{i}", "truth": c == "B"} for i, c in enumerate(pattern)],
            "explanation": "Penjelasan." + jawaban}


class BalanceTest(unittest.TestCase):
    def test_spreads_patterns_and_keeps_truths(self):
        items = [_item(n, "BSBS") for n in range(12)]
        before = {x["id"]: sorted((s["text"], s["truth"]) for s in x["statements"]) for x in items}
        bal.balance(items, Counter())
        counts = Counter(bal._pattern(x["statements"]) for x in items)
        self.assertEqual(len(counts), 6)                      # all 6 two-true patterns used
        self.assertLessEqual(max(counts.values()), 2)
        for x in items:                                       # same statements, same truth each
            self.assertEqual(sorted((s["text"], s["truth"]) for s in x["statements"]), before[x["id"]])

    def test_rewrites_jawaban_line_in_both_styles(self):
        a, b = _item(1, "BSBS"), _item(2, "BSBS", " Jawaban: BSBS")
        bal.balance([a, b], Counter({"BSBS": 5}))
        self.assertTrue(a["explanation"].endswith("Jawaban: " + " ".join(bal._pattern(a["statements"]))))
        self.assertTrue(b["explanation"].endswith("Jawaban: " + bal._pattern(b["statements"])))

    def test_returns_only_changed_items_and_leaves_mc_alone(self):
        mc = {"id": "x.t.a.99", "kind": "mc", "options": [], "explanation": "e"}
        items = [_item(1, "BBSS"), mc]
        changed = bal.balance(items, Counter({"BBSS": 9}))
        self.assertEqual([x["id"] for x in changed], ["x.t.a.01"])
        self.assertNotEqual(bal._pattern(items[0]["statements"]), "BBSS")


if __name__ == "__main__":
    unittest.main()

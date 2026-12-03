"""Spread the true/false answer patterns of a topic's B/S questions so no pattern dominates.

Usage: python tools/osn_balance_bs.py <subject> <topic> <out.json>

Writers tend to put the true and false statements in the same order (B S B S again and again), which
students learn to guess. This reorders the statements of each B/S item (keeping how many are true),
choosing each time the pattern used least so far in the subject, and rewrites a "Jawaban: B S B S" line
in the explanation to match. Items whose order changes are written to out.json as {"cards": [],
"items": [...]}, ready for `osn_pipeline.py merge`; their reviews then need a new check.
"""
import itertools
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JAWABAN = re.compile(r"(Jawaban:\s*)([BS](?: ?[BS])+)")


def _pattern(statements: list) -> str:
    return "".join("B" if s["truth"] else "S" for s in statements)


def _items(subject: str, topic: str) -> list:
    d = json.loads((ROOT / "content" / "osn" / subject / "items" / f"{topic}.json").read_text(encoding="utf-8"))
    return d if isinstance(d, list) else d["items"]


def subject_patterns(subject: str, skip_topic: str) -> Counter:
    """Patterns of the B/S items in the subject's other topics."""
    used = Counter()
    for f in sorted((ROOT / "content" / "osn" / subject / "items").glob("*.json")):
        if f.stem != skip_topic:
            used.update(_pattern(x["statements"]) for x in _items(subject, f.stem) if x["kind"] == "bs")
    return used


def balance(items: list, used: Counter) -> list:
    """Reorder the statements of the bs items in place; return the items that changed. `used` counts
    patterns already placed and is updated."""
    changed = []
    for item in sorted((x for x in items if x["kind"] == "bs"), key=lambda x: x["id"]):
        st = item["statements"]
        old = _pattern(st)
        rng = random.Random(item["id"])
        choices = sorted(set("".join(p) for p in itertools.permutations(old)))
        least = min(used[p] for p in choices)
        target = rng.choice([p for p in choices if used[p] == least])
        used[target] += 1
        if target == old:
            continue
        trues = [s for s in st if s["truth"]]
        falses = [s for s in st if not s["truth"]]
        rng.shuffle(trues)
        rng.shuffle(falses)
        item["statements"] = [trues.pop() if c == "B" else falses.pop() for c in target]
        spaced = " " in (JAWABAN.search(item["explanation"]) or [None, "", "B"])[2]
        new = " ".join(target) if spaced else target
        item["explanation"] = JAWABAN.sub(lambda m: m.group(1) + new, item["explanation"])
        changed.append(item)
    return changed


def main(argv: list[str]) -> int:
    subject, topic, out = argv
    items = _items(subject, topic)
    changed = balance(items, subject_patterns(subject, topic))
    Path(out).write_text(json.dumps({"cards": [], "items": changed}, ensure_ascii=False, indent=1), encoding="utf-8")
    after = Counter(_pattern(x["statements"]) for x in items if x["kind"] == "bs")
    print(f"{subject}/{topic}: {len(changed)} items reordered; patterns now {dict(after.most_common())}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Writer inputs for one OSN topic: K atoms in chunks of at most 8, P atoms in their own chunk(s).
Usage: python make_inputs.py <subject> <topic>   (run from the repo root)
Writes scratchpad/write/<subject>-<topic>-<n>.in.json and prints one line per file."""
import json
import math
import subprocess
import sys
from pathlib import Path

W = Path(__file__).resolve().parent.parent / "write"


def chunks(xs, size=8):
    if not xs:
        return []
    n = math.ceil(len(xs) / size)
    k, r = divmod(len(xs), n)
    out, i = [], 0
    for j in range(n):
        m = k + (1 if j < r else 0)
        out.append(xs[i:i + m])
        i += m
    return out


def main(subject, topic):
    todo = json.loads(subprocess.run([sys.executable, "tools/osn_pipeline.py", "todo", subject],
                                     capture_output=True, text=True, check=True).stdout)
    entry = next(t for t in todo if t["topic"] == topic)
    atoms = entry["write"]
    fmt = json.loads(Path(f"content/osn/{subject}/syllabus.json").read_text(encoding="utf-8"))["exam_format"]
    groups = [(str(i + 1), g) for i, g in enumerate(chunks([a for a in atoms if a["level"] == "K"]))]
    p = chunks([a for a in atoms if a["level"] != "K"])
    groups += [("P" if len(p) == 1 else f"P{i + 1}", g) for i, g in enumerate(p)]
    W.mkdir(exist_ok=True)
    for name, g in groups:
        mine = {a["id"] for a in g}
        others = "; ".join(f'{a["id"]}: {a["title"]}' for a in atoms if a["id"] not in mine)
        d = {"subject": subject, "topic": topic, "exam_format": fmt, "atoms": g,
             "neighbours": "other atoms of this topic, written by other writers (do not cover them): " + others,
             "problems": []}
        f = W / f"{subject}-{topic}-{name}.in.json"
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f, len(g), "atoms", "".join(a["level"] for a in g))


if __name__ == "__main__":
    main(*sys.argv[1:])

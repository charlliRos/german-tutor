"""Stage 4-6 of the OSN loop for one topic: combine the writers' outputs, merge, balance B/S, split into checker parts.
Usage: python tools/osn_workflow/stage.py <scratchpad>/pilot <subject> <topic>
Reads pilot/<subject>-<topic>-<chunk>.json (chunks found by glob, P* chunks join the last K part);
writes pilot/<topic>-part-N.json + .blind.json (N = 1..4 or fewer) and prints the part names (use NAME=<topic>-part-N)."""
import glob, json, subprocess, sys
from pathlib import Path

pilot, subject, topic = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
PY = sys.executable
files = sorted(glob.glob(str(pilot / f"{subject}-{topic}-*.json")))
files = [f for f in files if not f.endswith((".blind.json", ".in.json")) and "-all" not in f]
groups, allc, alli = {}, [], []
for f in files:
    name = Path(f).stem.split("-")[-1]
    d = json.load(open(f))
    groups[name] = {c["atom"] for c in d["cards"]}
    allc += d["cards"]; alli += d["items"]
allf = pilot / f"{subject}-{topic}-all.json"
json.dump({"cards": allc, "items": alli}, open(allf, "w"), ensure_ascii=False, indent=1)
def run(*a): print(subprocess.run([PY, *a], capture_output=True, text=True).stdout.strip())
run("tools/osn_pipeline.py", "merge", subject, topic, str(allf))
bal = pilot / f"{topic}-bal.json"
run("tools/osn_balance_bs.py", subject, topic, str(bal)); run("tools/osn_pipeline.py", "merge", subject, topic, str(bal))
ks = [n for n in groups if not n.startswith("P")]; ps = [n for n in groups if n.startswith("P")]
for p in ps if ks else []: groups[ks[-1]] |= groups.pop(p)
repo_c = json.load(open(f"content/osn/{subject}/cards/{topic}.json"))["cards"]
r = json.load(open(f"content/osn/{subject}/items/{topic}.json")); repo_i = r["items"] if isinstance(r, dict) else r
for n, (name, atoms) in enumerate(sorted(groups.items()), 1):
    part = pilot / f"{topic}-part-{n}.json"
    json.dump({"cards": [c for c in repo_c if c["atom"] in atoms], "items": [i for i in repo_i if i["atoms"][0] in atoms]},
              open(part, "w"), ensure_ascii=False, indent=1)
    run("tools/osn_workflow/blind.py", str(part)); print("NAME", f"{topic}-part-{n}", "atoms", len(atoms))
todo = json.loads(subprocess.run([PY, "tools/osn_pipeline.py", "todo", subject], capture_output=True, text=True).stdout)
left = [a["id"] for t in todo if t["topic"] == topic for a in t["write"]]
print("ATOMS STILL MISSING (write them before the checkers):" if left else "all atoms of the topic are written", left or "")

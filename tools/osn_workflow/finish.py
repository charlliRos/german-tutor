"""After checkers' fixes are applied: re-merge (records versions) and record the checkers' verdicts. An entry still
marked "fix" stays held back: have it checked again (a new check file saying "ok") once it is corrected: the file written last wins.
Usage: python tools/osn_workflow/finish.py <pilot dir> <subject> <topic> <model text>  (reads pilot/check-<topic>-part-*.json)"""
import glob, json, os, subprocess, sys, tempfile
pilot, subject, topic, model = sys.argv[1:5]
cards = json.load(open(f"content/osn/{subject}/cards/{topic}.json"))["cards"]
r = json.load(open(f"content/osn/{subject}/items/{topic}.json")); items = r["items"] if isinstance(r, dict) else r
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
    json.dump({"cards": cards, "items": items}, t, ensure_ascii=False)
v = []
for f in sorted(glob.glob(f"{pilot}/check-{topic}-part-*.json"), key=os.path.getmtime):
    for e in json.load(open(f)): v.append({"id": e["id"], "verdict": e["verdict"], "problem": e.get("problem", "")})
vf = f"{pilot}/{topic}-verdicts.json"; json.dump(v, open(vf, "w"))
for a in (["merge", subject, topic, t.name], ["review", subject, topic, vf, "--model", model]):
    print(subprocess.run([sys.executable, "tools/osn_pipeline.py", *a], capture_output=True, text=True).stdout.strip())

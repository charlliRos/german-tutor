"""python assemble.py <a2|b1> <NN>  -> content/exams/<lvl>_<NN>.json from the three part files (run from repo root)."""
import json, sys, pathlib
lvl, nn = sys.argv[1], sys.argv[2]
E = pathlib.Path(__file__).parent
base = json.load(open(f"content/exams/{lvl}_01.json", encoding="utf-8"))
parts = []
for g in ("reading", "listening", "output"):
    parts += json.load(open(E / f"{lvl}-{nn}-{g}.json", encoding="utf-8"))["parts"]
ref = [p["id"] for p in base["parts"]]
assert [p["id"] for p in parts] == ref, ([p["id"] for p in parts], ref)
exam = {k: base[k] for k in ("level", "style", "official_practice")}
exam = {"id": f"{lvl}-{nn}", "level": base["level"], "style": base["style"],
        "title": base["title"].replace("· 1", f"· {int(nn)}"), "about_en": base["about_en"],
        "official_practice": base["official_practice"], "parts": parts}
json.dump(exam, open(f"content/exams/{lvl}_{nn}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(exam["id"], exam["title"], len(parts), "parts")

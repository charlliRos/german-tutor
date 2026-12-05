"""Usage: python blind.py <NAME>  -> writes <NAME>.blind.json without answers/explanations/model answers/keywords."""
import json, sys, pathlib
d = pathlib.Path(__file__).parent
raw = json.load(open(d / f"{sys.argv[1]}.json", encoding="utf-8"))
DROP = {"answer", "explain_en", "model_de", "point_keywords", "keywords"}
def strip(o):
    if isinstance(o, dict): return {k: strip(v) for k, v in o.items() if k not in DROP}
    if isinstance(o, list): return [strip(v) for v in o]
    return o
json.dump(strip(raw), open(d / f"{sys.argv[1]}.blind.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

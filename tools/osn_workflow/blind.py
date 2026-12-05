"""Split a writer file into <name>.blind.json (no keys) and keep the original as the key file."""
import json, sys, copy
KEYS = {"truth", "answer", "why", "explanation", "true_version", "misconception", "steps"}
def strip(x):
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k not in KEYS}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x
src = sys.argv[1]; d = json.load(open(src))
out = {"items": strip(d.get("items", [])), "cards_count": len(d.get("cards", []))}
dst = src.replace(".json", ".blind.json"); json.dump(out, open(dst, "w"), ensure_ascii=False, indent=1); print(dst)

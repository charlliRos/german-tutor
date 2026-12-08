"""Apply checker fixes as exact text replacements: python tools/osn_workflow/apply_replace.py <subject> <topic> fixes.json
fixes.json = [{"id": "<item id or card atom id>", "old": "...", "new": "..."}]. Each old text must occur exactly once in that entry."""
import json, sys
subject, topic, fixes = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3]))
paths = {"items": f"content/osn/{subject}/items/{topic}.json", "cards": f"content/osn/{subject}/cards/{topic}.json"}
docs = {k: json.load(open(p)) for k, p in paths.items()}
def seq(d, k): return d if isinstance(d, list) else d[k]
def rep(o, a, b):
    n = 0
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str) and a in v: o[k] = v.replace(a, b); n += v.count(a)
            else: n += rep(v, a, b)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            if isinstance(v, str) and a in v: o[i] = v.replace(a, b); n += v.count(a)
            else: n += rep(v, a, b)
    return n
for f in fixes:
    ents = [x for x in seq(docs["items"], "items") if x.get("id") == f["id"]] + \
           [x for x in seq(docs["cards"], "cards") if x.get("atom") == f["id"]]
    assert len(ents) == 1, (f["id"], len(ents))
    n = rep(ents[0], f["old"], f["new"])
    assert n == 1, (f["id"], f["old"][:40], n)
for k, p in paths.items(): json.dump(docs[k], open(p, "w"), ensure_ascii=False, indent=1)
print(len(fixes), "fixes applied")

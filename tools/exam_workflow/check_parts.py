"""Usage (repo root): python check_parts.py <level A2|B1> <file.json>  -- file is {"parts":[...]}; prints problems or OK."""
import json, sys
sys.path.insert(0, ".")
from app.exams import check_exam
level, f = sys.argv[1], sys.argv[2]
raw = json.load(open(f, encoding="utf-8"))
exam = {"id": "x", "level": level, "style": "x", "title": "x", "parts": raw["parts"]}
p = check_exam(exam, "draft")
p = [x for x in p if "picture" not in x]
print("\n".join(p) if p else "OK", f"({len(raw['parts'])} parts)")

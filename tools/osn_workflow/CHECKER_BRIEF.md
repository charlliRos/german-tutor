# Checker brief (OSN content)
Repo: /home/agile/gtutor-ref. Do not edit anything in the repo.
Let P=/tmp/claude-1001/-home-agile-gtutor-ref/ab4eae41-80f2-43f3-9c7e-64e409274bad/scratchpad/pilot.

1. Read tools/osn_prompts/check.md (your full instructions) and tools/osn_prompts/CONTENT_FORMAT.md if it exists.
2. First read ONLY $P/<NAME>.blind.json (no answer keys), answer every item yourself, and write your answers to $P/blind-<NAME>.txt BEFORE opening the keyed file.
3. Then read $P/<NAME>.json (with keys) and judge every card and item as check.md says. For calc items, run from the repo root `/tmp/gtenv/bin/python tools/osn_pipeline.py eval '<template json>' --set name=value` at both ends of each range and check the numbers are realistic.
4. Judge the OSN-P atoms named in your task at provincial depth; all other atoms are OSN-K level.
5. Write $P/check-<NAME>.json: a JSON array with one entry per card (id = the card's atom id) and per item (id = item id): {"id","verdict":"ok"|"fix","problem"}. For every fix, give the exact replacement text (which field, old text, new text) so it can be applied without further judgment.
Report back only: counts of ok/fix and one line per fix.

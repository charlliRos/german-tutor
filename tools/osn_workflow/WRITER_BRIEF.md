# Writer brief (OSN content)
Repo: /home/agile/gtutor-ref. Do not edit anything in the repo; write only your output file.
Let S=/tmp/claude-1001/-home-agile-gtutor-ref/ab4eae41-80f2-43f3-9c7e-64e409274bad/scratchpad.

1. Read tools/osn_prompts/write.md (your full instructions) and tools/osn_prompts/CONTENT_FORMAT.md if it exists.
2. Your input is $S/write/<NAME>.in.json (atoms to write, neighbours not to cover, exam format).
3. Look at the already released items in content/osn/<subject>/items/*.json so you do not repeat their questions.
4. Every wrong mc option must carry a "misconception"; every false B/S statement needs "true_version" and "misconception".
5. For every calc template, run from the repo root: /tmp/gtenv/bin/python tools/osn_pipeline.py eval '<template json>' --set name=value at both ends of every range, and check the numbers are realistic.
6. Write $S/pilot/<NAME>.json as {"cards":[...],"items":[...]} and confirm it loads as JSON.
Report back only: card/item counts, kinds, B/S true-count spread, and the calc eval results.

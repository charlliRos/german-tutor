# OSN loop playbook (controller = the main Claude session; agents = sonnet or haiku only, never fable/opus)

Goal: every topic of kimia (K first, then P) and biologi has study cards + checked items, released one topic at a time.
The loop ends ONLY when `python tools/osn_pipeline.py todo kimia` and `... todo biologi` both print `[]`
(or only topics the user has said to skip). Never stop earlier because of rate limits, a failed check or a long wait:
re-arm ScheduleWakeup (same prompt) and carry on. A stage that fails is fixed, not skipped.

Interpreter: /tmp/gtenv/bin/python. Scratchpad S = the session scratchpad (write/, pilot/); state file S/osn_loop_state.md
(one line: topic, stage, agent ids). If S is gone, recreate S/write and S/pilot and re-derive state from `todo`.

## One round = one topic (order: kimia in syllabus order, then biologi; alternate subjects if one is blocked)
1. `python tools/osn_pipeline.py todo <subject>`: first entry = next topic.
2. Inputs: `python tools/osn_workflow/make_inputs.py <subject> <topic>` writes tools/write/<subject>-<topic>-<n>.in.json;
   copy/move them to S/write/. (K atoms in chunks of <=8, P atoms own chunk.)
3. Writers: one sonnet agent per input, up to 6 at once. Brief = tools/osn_workflow/WRITER_BRIEF.md with <NAME> filled in.
   Optional reference only: dareshub lessons content/..., /home/agile/wt-labels/content/anak.osn-sma-<subject>.bab-N/1.0.0/lesson.json
   (shallow, unreviewed; never copy blindly). Output S/pilot/<NAME>.json.
4. Combine all outputs of the topic into one {"cards":[...],"items":[...]}; `osn_pipeline.py merge <subject> <topic> <file>`.
5. B/S balance: `osn_balance_bs.py <subject> <topic> out.json` then merge out.json.
6. Blind split: `python tools/osn_workflow/blind.py <pilot file>` (4 parts of the merged topic), then 4 checker agents
   (sonnet) with tools/osn_workflow/CHECKER_BRIEF.md. All items answered blind first; keys must match.
7. Apply every "fix" (edit the items/cards files), re-merge if needed, then record verdicts:
   `osn_pipeline.py review <subject> <topic> <verdicts.json>` (finish.py records what the check files say; a fix that changes text needs a re-check
   of that item by a fresh checker).
8. Validate: `tools/validate_osn.py kimia` and `biologi`, `tools/validate_content.py` (0 errors), `python tools/phoneme_cache.py`
   only if speakable German content changed, then full tests `/tmp/gtenv/bin/python -m unittest discover tests` (all OK).
9. Commit with the usual attribution, push. Update docs/OSN_STATUS.md (live count) every 3 topics and at the end.
10. Next topic. If an agent hits a rate limit (429), wait with ScheduleWakeup (>=1200 s) and SendMessage-resume the agent.

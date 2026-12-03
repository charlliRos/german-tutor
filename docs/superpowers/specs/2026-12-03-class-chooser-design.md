# Class chooser (front page) — short design

**Intent.** `gtutor` will host three classes: GTutor (German), OSN Biologi and OSN Kimia. The two OSN classes
are being designed separately; for now they show "coming soon".

**Goals.** A front page to pick the class; GTutor works exactly as today; OSN picks show a coming-soon screen and
return to the chooser. **Non-goals:** any OSN content. **Anti-goal:** slowing down or confusing existing students.

**Approaches.** (a) Chooser before the name chooser (picked: the class decides which course the profile is for);
(b) chooser after the name; (c) a menu item inside the German menu. (b) and (c) bury the OSN classes inside the
German course.

**Design (approved).**
- First screen: plain panel "GTutor · Pilih kelas · Choose your class", options 1 GTutor: German (default),
  2 OSN Biologi (coming soon), 3 OSN Kimia (coming soon). Keys: Enter/1, 2, 3, q.
- 2/3: panel titled with the class, "Segera hadir! · Coming soon!" and a line pointing to GTutor; Enter goes back.
- Skipped when `--profile` is given or a command runs (`report`, `update`, `host`, `join`).
- Nothing saved or sent to analytics for an OSN pick. Fritz & Pip appear only after GTutor.
- A small function in `app/main.py`, with tests: 2/3 return to the chooser, Enter/1 continue, q quits.

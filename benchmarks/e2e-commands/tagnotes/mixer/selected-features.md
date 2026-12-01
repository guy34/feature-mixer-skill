# TagNotes: feature selection

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:30+00:00 by `fm.py report feature-selection` from the workspace files named below. Edit those files, not this one.

Decided by: the recorded include / exclude / defer / conditional rules (fm.py select).

## Decisions

| Id | Feature | Decision |
| --- | --- | --- |
| A-F001 | Add a note | included |
| A-F002 | List notes | included |
| A-F003 | Delete a note | included |
| B-F001 | Label an item | included |
| B-F002 | Remove a label | included (condition met) |
| B-F003 | Find items by label | included |
| B-F004 | Label counts | deferred |

## Conditional rules

- B-F002 only if B-F001

## Missing dependency warnings

- none

## Revisions

- 2026-11-13T19:28:29+00:00: include A-F001, A-F002, A-F003, B-F001, B-F003; exclude -; defer B-F004; if B-F002:B-F001 (the user's first choice)
- 2026-11-13T19:28:29+00:00: include -; exclude B-F001; defer -; if - (what-if, undone next)
- 2026-11-13T19:28:29+00:00: include B-F001; exclude -; defer -; if - (back to the user's choice)

Features are never added to the selection by the tools; the menu picks in `feature-menu.csv` and the unified features in `merge-plan.json` follow these decisions.

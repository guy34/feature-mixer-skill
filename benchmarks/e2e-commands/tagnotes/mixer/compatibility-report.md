# TagNotes: compatibility analysis

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:30+00:00 by `fm.py report compatibility-analysis` from the workspace files named below. Edit those files, not this one.

Verdict: **COMPATIBLE**, risk 0.0 (low). Source: `compat/compatibility-matrix.json`.

## database:workflow:label-item

- Hypothetical (from reports or reasoning) · severity high · status resolved
- Affected: apps A, B; features A-F003, B-F001
- Evidence: no code location; reasoning: B labels free-text items that nothing checks; A deletes notes by id. Merged as they are, labels would point at notes that no longer exist, and a typo would label a note that does not exist
- Expected failure: The sources enforce different values for the same rule; one feature's behaviour changes after the merge.
- Strategies:
  - Make the differing behaviour a setting with a documented default: risk low, data loss none, reversibility easy
  - Drop one of the features: risk low, data loss none, reversibility easy
  - Choose one requirement with the user; the other side changes or is dropped: risk medium, data loss none, reversibility moderate
- Recommended: Labels reference note ids with a foreign key, ON DELETE CASCADE
- Decided: Labels reference note ids (label.note_id -> note.id, ON DELETE CASCADE); labelling a missing note is an error (D01) (by demo operator (stands in for the user), 2026-11-14)

## deployment:env-collision:XDG_DATA_HOME

- Confirmed (read from code) · severity low · status resolved
- Affected: apps A, B
- Evidence: A:jotter/db.py:8; B:labeller/store.py:8 (env var XDG_DATA_HOME is read by several sources; check it means the same in each)
- Expected failure: Two sources use the same setting name or port for different things; one overrides the other at deploy time.
- Strategies:
  - Rename or namespace one side (path, table, env var, port): risk low, data loss none, reversibility easy
  - Make the differing behaviour a setting with a documented default: risk low, data loss none, reversibility easy
  - Drop one of the features: risk low, data loss none, reversibility easy
- Recommended: Rename or namespace one side (path, table, env var, port)
- Decided: Same meaning in both (the XDG base directory); one file, tagnotes.db, in XDG_DATA_HOME, overridable with TAGNOTES_DB (D02) (by demo operator (stands in for the user), 2026-11-14)


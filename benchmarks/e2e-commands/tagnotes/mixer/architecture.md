# TagNotes: architecture design

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:31+00:00 by `fm.py report architecture-design` from the workspace files named below. Edit those files, not this one.

Style: modular-monolith; full design in `design/architecture.md`, `design/architecture.json`, `design/migration-plan.md`.

## Modules

- db: the database file, schema, foreign keys (features ; depends on nothing)
- notes: add, list, delete notes (features M01, M02, M03; depends on db)
- labels: label, unlabel, find by label (features M04, M05, M06; depends on db, notes)
- cli: the tagnotes command (features ; depends on notes, labels)

## Data model

- note from A:note: id, title, body, created
- label from B:label: note_id, name, added

## API


## Architecture decision records

| Id | Decision | Settles | Why |
| --- | --- | --- | --- |
| D01 | Labels reference note ids with a foreign key, ON DELETE CASCADE | database:workflow:label-item | no label can point at a missing note, and deleting a note removes its labels |
| D02 | One database file: TAGNOTES_DB, else XDG_DATA_HOME/tagnotes.db | deployment:env-collision:XDG_DATA_HOME | both sources read XDG_DATA_HOME with the same meaning |
| D03 | argparse instead of click; no third-party dependency | the user asked for a tool with nothing to install | two small commands groups merge into one parser; click adds nothing the app needs |

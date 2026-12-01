# TagNotes: architecture

## Stack
Python 3.8+, standard library only (argparse, sqlite3). Decisions D01-D03 in `architecture.json`.

## Modules
db (file, schema, foreign keys) <- notes (U01) <- labels (U02) <- cli.

## Data model
`note(id, title, body, created)` from A. `label(note_id -> note.id ON DELETE CASCADE, name, added)`, primary key
(note_id, name), from B with the item made a note id (D01).

## Authentication and authorization
None: a local single-user tool, as both sources.

## API
No HTTP API. The command line: `add`, `list [--label]`, `delete`, `label`, `unlabel`.

## Navigation
Not applicable (command line).

## Design system
Not applicable (command line).

## Configuration
`--db`, else `TAGNOTES_DB`, else `$XDG_DATA_HOME/tagnotes.db` (D02).

## Roadmap
V1: notes and labels, in three plan units (IU001 storage and notes, IU002 labels, IU003 the command and the
journey test).

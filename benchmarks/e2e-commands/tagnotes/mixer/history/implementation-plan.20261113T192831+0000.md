# TagNotes: implementation plan

Project FM-b6cfaf5c73 · generated 2026-11-13T19:28:31+00:00 by `fm.py report implementation-plan` from the workspace files named below. Edit those files, not this one.

Approval: waiting for the user · fingerprint `1dcce8d6919a2353`. Not executed by this step.

## IU001 Storage and notes

- Features: U01
- Depends on: nothing
- Files: create tagnotes/__init__.py, tagnotes/db.py, tagnotes/schema.sql, tagnotes/notes.py, tests/__init__.py, tests/test_notes.py, pyproject.toml, README.md, .env.example; modify -; remove -
- Expected behaviour: Add a note (title required), list notes newest first, delete a note by id (unknown id is an error); the database file follows TAGNOTES_DB, else XDG_DATA_HOME (D02)
- Tests: tests.test_notes.NotesTest
- Migration: none
- Needs approval for: apply-patch, run-tests

## IU002 Labels on notes

- Features: U02
- Depends on: IU001
- Files: create tagnotes/labels.py, tests/test_labels.py; modify tagnotes/schema.sql; remove -
- Expected behaviour: Label a note (normalised, added once; a missing note is an error), remove a label, find notes by label newest first; deleting a note removes its labels (D01)
- Tests: tests.test_labels.LabelsTest
- Migration: none
- Needs approval for: apply-patch, run-tests

## IU003 The tagnotes command and the journey test

- Features: U01, U02
- Depends on: IU001, IU002
- Files: create tagnotes/cli.py, tagnotes/__main__.py, tests/test_journey.py; modify README.md; remove -
- Expected behaviour: tagnotes add/list/delete/label/unlabel on a real database file; errors give exit code 1 and a message (D03: argparse, no click)
- Tests: tests.test_journey.JourneyTest
- Migration: none
- Needs approval for: apply-patch, run-tests


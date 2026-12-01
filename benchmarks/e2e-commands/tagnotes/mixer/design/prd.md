# TagNotes: product requirements

## Problem
Notes live in Jotter and labels in Labeller; labelling a note means typing its id into another tool, and nothing
stops a label from pointing at a note that was deleted.

## Users
The user, on their own machine, from the command line.

## Core loop
Add a note (optionally with labels), list notes or the notes with a label, label and unlabel, delete.

## Features
- U01 Notes (M01 add, M02 list newest first, M03 delete) from A
- U02 Labels on notes (M04 label, M05 remove a label, M06 find notes by label) from B, rebuilt on note ids
- Deferred: M07 label counts

## User journeys
1. `tagnotes add "Buy milk" --label errands`, then `tagnotes list --label errands` shows it.
2. `tagnotes delete <id>`: the note and its labels are gone.

## Acceptance criteria
- An empty title is refused; labels are normalised; adding a label twice keeps one.
- Labelling a missing note fails with a message and exit code 1.
- Deleting a note leaves no label behind.

## Out of scope
Label counts (deferred), sync, several users, a web interface.

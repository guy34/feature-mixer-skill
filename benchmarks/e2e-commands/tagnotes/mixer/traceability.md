# Traceability

verified 2, failing 0, implemented-unverified 0, planned 0, untraceable 0. Verified run: 20261113T192833394486Z-091e7e.

| feature | status | source (code / docs) | changes | tests passed | gaps |
|---|---|---|---|---|---|
| U01 Notes | verified | 7 / 0 | 13 | 7/7 | - |
| U02 Labels on notes | verified | 8 / 0 | 7 | 7/7 | - |

## Chains

- **U01 Notes**
  - requirement: Add a note with a required title and an optional body; list notes newest first; delete a note by id (an unknown id is an error), which also removes its labels.
  - source: A:A-F001 sources/jotter/jotter/schema.sql:1, sources/jotter/jotter/notes.py:4, sources/jotter/jotter/cli.py:7; A:A-F002 sources/jotter/jotter/notes.py:13, sources/jotter/jotter/cli.py:7; A:A-F003 sources/jotter/jotter/notes.py:17, sources/jotter/jotter/cli.py:7
  - modifications: P01 add .env.example (applied); P01 add README.md (applied); P01 add pyproject.toml (applied); P01 add tagnotes/__init__.py (applied); P01 add tagnotes/db.py (applied); P01 add tagnotes/notes.py (applied); P01 add tagnotes/schema.sql (applied); P01 add tests/__init__.py (applied); P01 add tests/test_notes.py (applied); P03 modify README.md (applied); P03 add tagnotes/__main__.py (applied); P03 add tagnotes/cli.py (applied); P03 add tests/test_journey.py (applied)
  - tests and results: test_add_needs_a_title=passed; test_list_is_newest_first=passed; test_delete=passed; test_default_path_follows_the_environment=passed; test_add_label_find_unlabel_delete=passed; test_errors_are_reported_not_raised=passed; test_deleting_a_note_removes_its_labels=passed
- **U02 Labels on notes**
  - requirement: Label a note (normalised: lower case, dashes, at most 30 characters; adding twice has no effect); remove a label; find the notes carrying a label, newest first. Labelling a missing note is an error.
  - source: B:B-F001 sources/labeller/labeller/schema.sql:1, sources/labeller/labeller/labels.py:8, sources/labeller/labeller/labels.py:15; B:B-F002 sources/labeller/labeller/labels.py:21, sources/labeller/labeller/cli.py:7; B:B-F003 sources/labeller/labeller/labels.py:27, sources/labeller/labeller/cli.py:7
  - modifications: P02 add tagnotes/labels.py (applied); P02 modify tagnotes/schema.sql (applied); P02 add tests/test_labels.py (applied); P03 modify README.md (applied); P03 add tagnotes/__main__.py (applied); P03 add tagnotes/cli.py (applied); P03 add tests/test_journey.py (applied)
  - tests and results: test_labels_are_normalised_and_added_once=passed; test_labelling_a_missing_note_is_an_error=passed; test_remove_is_harmless_when_missing=passed; test_find_notes_by_label_newest_first=passed; test_deleting_a_note_removes_its_labels=passed; test_add_label_find_unlabel_delete=passed; test_errors_are_reported_not_raised=passed

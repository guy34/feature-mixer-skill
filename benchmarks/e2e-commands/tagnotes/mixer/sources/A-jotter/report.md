# Jotter (A): reverse-engineering report

App id: A · Access: own-code · Licence: MIT · Code reuse: allowed
Coverage: complete · Size: S

## Summary

Jotter keeps short notes in a SQLite file through a small click CLI.

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| A-R01 | local-directory | sources/jotter | 2026-11-14 | the user's own code, MIT (LICENSE) |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| A-E01 | A-R01 | observed | `sources/jotter/jotter/schema.sql:1` | note table: integer id, title (required), body, created |
| A-E02 | A-R01 | observed | `sources/jotter/jotter/notes.py:4` | add_note: title trimmed and required, ValueError otherwise |
| A-E03 | A-R01 | observed | `sources/jotter/jotter/notes.py:13` | list_notes: newest first (created, then id) |
| A-E04 | A-R01 | observed | `sources/jotter/jotter/notes.py:17` | delete_note: KeyError when the note does not exist |
| A-E05 | A-R01 | observed | `sources/jotter/jotter/cli.py:7` | click CLI: add, list, delete; database from --db or JOTTER_DB |
| A-E06 | A-R01 | observed | `mixer/sources/A-jotter/security-audit.json` | security_audit.py: no findings |

## Features

### A-F001 Add a note

- **Evidence:** A-E01, A-E02, A-E05
- **Description:** Save a note with a title and an optional body.
- **Observed behaviour:** `jot add TITLE [--body B]` prints the new id.
- **Business logic:** Title required after trimming.
- **Data requirements:** ['note(title, body)']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### A-F002 List notes

- **Evidence:** A-E03, A-E05
- **Description:** Show every note, newest first.
- **Observed behaviour:** `jot list` prints id, date and title per line.
- **Business logic:** Newest first; ties by id.
- **Data requirements:** ['note']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### A-F003 Delete a note

- **Evidence:** A-E04, A-E05
- **Description:** Remove a note by id.
- **Observed behaviour:** `jot delete ID`; an unknown id is an error.
- **Business logic:** Missing id raises KeyError.
- **Data requirements:** ['note']
- **Dependencies:** none
- **Basis / confidence:** observed / high

## Data model

- `note`: id integer, title text, body text, created timestamp (A-E01)

## Unknowns

- none

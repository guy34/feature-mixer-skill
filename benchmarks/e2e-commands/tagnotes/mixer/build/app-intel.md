# Repository intelligence: T

14 files, 10 code files, 33 symbols, 0 routes, 2 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| markdown | 1 | 18 | not analysed |
| other | 1 | 3 | not analysed |
| python | 10 | 309 | ast |
| sql | 1 | 13 | ddl-parser |
| toml | 1 | 10 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| database | SQLite | tagnotes/db.py:4 (import) |

## Architecture (inferred)

- **data access: raw SQL** (medium): tagnotes/labels.py, tagnotes/notes.py, tests/test_labels.py

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|

## Entities

- **note** (sql-table, tagnotes/schema.sql:1): 4 fields, key id
- **label** (sql-table, tagnotes/schema.sql:8): 3 fields, key note_id, name

## External services and configuration

- env vars: TAGNOTES_DB, XDG_DATA_HOME

## Authentication


## Duplicates

- none found

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

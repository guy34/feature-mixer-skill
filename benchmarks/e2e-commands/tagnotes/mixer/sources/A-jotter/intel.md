# Repository intelligence: A

8 files, 4 code files, 9 symbols, 0 routes, 1 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| markdown | 1 | 4 | not analysed |
| other | 1 | 21 | not analysed |
| python | 4 | 80 | ast |
| sql | 1 | 6 | ddl-parser |
| toml | 1 | 10 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| database | SQLite | jotter/db.py:2 (import) |

## Architecture (inferred)

- **data access: raw SQL** (medium): jotter/notes.py

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|

## Entities

- **note** (sql-table, jotter/schema.sql:1): 4 fields, key id

## External services and configuration

- env vars: JOTTER_DB, XDG_DATA_HOME

## Authentication


## Duplicates

- none found

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

# Repository intelligence: A

5 files, 1 code files, 2 symbols, 5 routes, 0 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| javascript | 1 | 134 | lexical |
| other | 4 | 67 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| auth | express-session | index.js (import) |

## Architecture (inferred)

- no pattern recognised

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|
| GET | `/` | (inline) | none-detected | index.js:84 |
| GET | `/login` | (inline) | none-detected | index.js:100 |
| POST | `/login` | (inline) | none-detected | index.js:104 |
| GET | `/logout` | (inline) | none-detected | index.js:92 |
| GET | `/restricted` | (inline) | required | index.js:88 |

## Entities


## External services and configuration


## Authentication

- session-cookie: index.js:0 (express-session)

## Duplicates

- none found

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

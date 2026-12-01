# Repository intelligence: A

22 files, 9 code files, 45 symbols, 13 routes, 2 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| css | 1 | 134 | not analysed |
| html | 6 | 116 | not analysed |
| other | 3 | 110 | not analysed |
| python | 9 | 600 | ast |
| sql | 2 | 28 | ddl-parser |
| toml | 1 | 45 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| database | SQLite | flaskr/db.py:1 (import) |
| test | pytest | tests/conftest.py:4 (import) |
| web | Flask | pyproject.toml (manifest (pyproject)) |

## Architecture (inferred)

- **application factory** (high): flaskr/__init__.py
- **data access: raw SQL** (medium): flaskr/auth.py, flaskr/blog.py, tests/test_auth.py, tests/test_blog.py

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|
| GET | `/` |  | none-detected | flaskr/__init__.py:46 |
| GET | `/` | index | none-detected | flaskr/blog.py:16 |
| GET | `/auth/login` | login | none-detected | flaskr/auth.py:84 |
| POST | `/auth/login` | login | none-detected | flaskr/auth.py:84 |
| GET | `/auth/logout` | logout | none-detected | flaskr/auth.py:112 |
| GET | `/auth/register` | register | none-detected | flaskr/auth.py:46 |
| POST | `/auth/register` | register | none-detected | flaskr/auth.py:46 |
| GET | `/create` | create | required | flaskr/blog.py:60 |
| POST | `/create` | create | required | flaskr/blog.py:60 |
| GET | `/hello` | create_app.hello | none-detected | flaskr/__init__.py:26 |
| POST | `/<int:id>/delete` | delete | required | flaskr/blog.py:113 |
| GET | `/<int:id>/update` | update | required | flaskr/blog.py:86 |
| POST | `/<int:id>/update` | update | required | flaskr/blog.py:86 |

## Entities

- **user** (sql-table, flaskr/schema.sql:7): 3 fields, key id
- **post** (sql-table, flaskr/schema.sql:13): 5 fields, key id

## External services and configuration


## Authentication

- password-hashing: flaskr/auth.py:11 (werkzeug.security)
- session-cookie: flaskr/auth.py:9 (flask.session)

## Duplicates

- duplicate-route: flaskr/__init__.py:46; flaskr/blog.py:16

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

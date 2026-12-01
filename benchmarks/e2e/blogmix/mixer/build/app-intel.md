# Repository intelligence: BlogMix

27 files, 12 code files, 71 symbols, 15 routes, 4 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| css | 1 | 134 | not analysed |
| html | 7 | 143 | not analysed |
| markdown | 1 | 34 | not analysed |
| other | 2 | 38 | not analysed |
| python | 12 | 971 | ast |
| sql | 3 | 38 | ddl-parser |
| toml | 1 | 10 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| database | SQLite | blogmix/db.py:1 (import) |
| web | Flask | blogmix/__init__.py:5 (import) |

## Architecture (inferred)

- **application factory** (high): blogmix/__init__.py
- **data access: raw SQL** (medium): blogmix/auth.py, blogmix/blog.py, blogmix/social.py, tests/test_social.py

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|
| GET | `/` |  | none-detected | blogmix/__init__.py:35 |
| GET | `/` | index | none-detected | blogmix/blog.py:16 |
| GET | `/auth/login` | login | none-detected | blogmix/auth.py:84 |
| POST | `/auth/login` | login | none-detected | blogmix/auth.py:84 |
| GET | `/auth/logout` | logout | none-detected | blogmix/auth.py:112 |
| GET | `/auth/register` | register | none-detected | blogmix/auth.py:46 |
| POST | `/auth/register` | register | none-detected | blogmix/auth.py:46 |
| GET | `/create` | create | required | blogmix/blog.py:60 |
| POST | `/create` | create | required | blogmix/blog.py:60 |
| GET | `/feed` | feed | required | blogmix/social.py:67 |
| POST | `/follow/<username>` | follow | required | blogmix/social.py:41 |
| POST | `/unfollow/<username>` | unfollow | required | blogmix/social.py:54 |
| POST | `/<int:id>/delete` | delete | required | blogmix/blog.py:113 |
| GET | `/<int:id>/update` | update | required | blogmix/blog.py:86 |
| POST | `/<int:id>/update` | update | required | blogmix/blog.py:86 |

## Entities

- **follows** (sql-table, blogmix/migrations/0001_follows.up.sql:2): 2 fields, key follower_id, followed_id
- **user** (sql-table, blogmix/schema.sql:7): 3 fields, key id
- **post** (sql-table, blogmix/schema.sql:13): 5 fields, key id
- **follows** (sql-table, blogmix/schema.sql:24): 2 fields, key follower_id, followed_id

## External services and configuration

- env vars: BLOGMIX_SECRET_KEY

## Authentication

- password-hashing: blogmix/auth.py:11 (werkzeug.security)
- session-cookie: blogmix/auth.py:9 (flask.session)

## Duplicates

- exact-clone (1.0): blogmix/social.py:43 follow; blogmix/social.py:56 unfollow
- duplicate-route: blogmix/__init__.py:35; blogmix/blog.py:16
- entity-defined-twice: blogmix/migrations/0001_follows.up.sql:2; blogmix/schema.sql:24

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

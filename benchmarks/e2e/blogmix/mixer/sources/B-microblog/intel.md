# Repository intelligence: B

73 files, 34 code files, 138 symbols, 35 routes, 6 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| html | 18 | 516 | not analysed |
| markdown | 1 | 5 | not analysed |
| other | 18 | 608 | not analysed |
| python | 34 | 1843 | ast |
| shell | 1 | 11 | not analysed |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| auth | Flask-Login | requirements.txt (manifest (requirements)) |
| auth | PyJWT | app/models.py:12 (import) |
| cache | Redis | requirements.txt (manifest (requirements)) |
| orm | SQLAlchemy | requirements.txt (manifest (requirements)) |
| queue | RQ | requirements.txt (manifest (requirements)) |
| templating | Jinja2 | requirements.txt (manifest (requirements)) |
| web | Flask | requirements.txt (manifest (requirements)) |

## Architecture (inferred)

- **application factory** (high): app/__init__.py
- **data access: ORM** (medium): app/models.py, app/models.py, app/models.py, app/models.py

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|
| GET | `/` | index | required | app/main/routes.py:25 |
| POST | `/` | index | required | app/main/routes.py:25 |
| DELETE | `/api/tokens` | revoke_token | required | app/api/tokens.py:14 |
| POST | `/api/tokens` | get_token | required | app/api/tokens.py:6 |
| GET | `/api/users` | get_users | required | app/api/users.py:16 |
| POST | `/api/users` | create_user | none-detected | app/api/users.py:45 |
| GET | `/api/users/<int:id>` | get_user | required | app/api/users.py:10 |
| PUT | `/api/users/<int:id>` | update_user | required | app/api/users.py:64 |
| GET | `/api/users/<int:id>/followers` | get_followers | required | app/api/users.py:25 |
| GET | `/api/users/<int:id>/following` | get_following | required | app/api/users.py:35 |
| GET | `/auth/login` | login | in-handler-check | app/auth/routes.py:14 |
| POST | `/auth/login` | login | in-handler-check | app/auth/routes.py:14 |
| GET | `/auth/logout` | logout | none-detected | app/auth/routes.py:33 |
| GET | `/auth/register` | register | in-handler-check | app/auth/routes.py:39 |
| POST | `/auth/register` | register | in-handler-check | app/auth/routes.py:39 |
| GET | `/auth/reset_password/<token>` | reset_password | in-handler-check | app/auth/routes.py:72 |
| POST | `/auth/reset_password/<token>` | reset_password | in-handler-check | app/auth/routes.py:72 |
| GET | `/auth/reset_password_request` | reset_password_request | in-handler-check | app/auth/routes.py:55 |
| POST | `/auth/reset_password_request` | reset_password_request | in-handler-check | app/auth/routes.py:55 |
| GET | `/edit_profile` | edit_profile | required | app/main/routes.py:97 |
| POST | `/edit_profile` | edit_profile | required | app/main/routes.py:97 |
| GET | `/explore` | explore | required | app/main/routes.py:54 |
| GET | `/export_posts` | export_posts | required | app/main/routes.py:219 |
| POST | `/follow/<username>` | follow | required | app/main/routes.py:114 |
| GET | `/index` | index | required | app/main/routes.py:26 |
| POST | `/index` | index | required | app/main/routes.py:26 |
| GET | `/messages` | messages | required | app/main/routes.py:199 |
| GET | `/notifications` | notifications | required | app/main/routes.py:230 |
| GET | `/search` | search | required | app/main/routes.py:165 |
| GET | `/send_message/<recipient>` | send_message | required | app/main/routes.py:181 |
| POST | `/send_message/<recipient>` | send_message | required | app/main/routes.py:181 |
| POST | `/translate` | translate_text | required | app/main/routes.py:156 |
| POST | `/unfollow/<username>` | unfollow | required | app/main/routes.py:135 |
| GET | `/user/<username>` | user | required | app/main/routes.py:71 |
| GET | `/user/<username>/popup` | user_popup | required | app/main/routes.py:89 |

## Entities

- **followers** (sqlalchemy-table, app/models.py:88): 2 fields, key follower_id, followed_id
- **User** (sqlalchemy, app/models.py:98): 9 fields, key id
- **Post** (sqlalchemy, app/models.py:287): 5 fields, key id
- **Message** (sqlalchemy, app/models.py:303): 5 fields, key id
- **Notification** (sqlalchemy, app/models.py:324): 5 fields, key id
- **Task** (sqlalchemy, app/models.py:338): 5 fields, key id

## External services and configuration

- Database: config.py:11 (env var DATABASE_URL)
- Elasticsearch: app/__init__.py:11 (package elasticsearch)
- Redis: app/__init__.py:12 (package redis)
- SMTP email: config.py:15 (env var MAIL_SERVER)
- host:api.cognitive.microsofttranslator.com: app/translate.py:15 (URL in code)
- host:www.gravatar.com: app/models.py:142 (URL in code)
- env vars: DATABASE_URL, ELASTICSEARCH_URL, LOG_TO_STDOUT, MAIL_PASSWORD, MAIL_PORT, MAIL_SERVER, MAIL_USERNAME, MAIL_USE_TLS, MS_TRANSLATOR_KEY, REDIS_URL, SECRET_KEY, SERVER_NAME

## Authentication

- basic: app/api/auth.py:2 (flask_httpauth)
- jwt: app/models.py:12 (jwt)
- password-hashing: app/models.py:11 (werkzeug.security)
- session-cookie: app/__init__.py:7 (flask_login)

## Duplicates

- near-clone (1.0): app/main/routes.py:116 follow; app/main/routes.py:137 unfollow

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

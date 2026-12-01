# Flaskr (A): reverse-engineering report

App id: A · Access: open-source · Licence: BSD-3-Clause · Code reuse: allowed
Coverage: complete · Size: S

## Summary

Flaskr is Flask's tutorial blog: members register, log in, write posts and edit or delete their own; everyone can read every post. Server-rendered, SQLite, two blueprints.

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| A-R01 | local-directory | sources/flaskr | 2026-11-10 | pallets/flask examples/tutorial, BSD-3-Clause (LICENSE.txt) |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| A-E01 | A-R01 | observed | `sources/flaskr/flaskr/schema.sql:7` | user table: integer id, unique username, password hash |
| A-E02 | A-R01 | observed | `sources/flaskr/flaskr/schema.sql:13` | post table: integer id, author_id -> user.id, created (default now), title, body |
| A-E03 | A-R01 | observed | `sources/flaskr/flaskr/auth.py:46` | register: username and password required, password hashed with werkzeug generate_password_hash, duplicate username refused |
| A-E04 | A-R01 | observed | `sources/flaskr/flaskr/auth.py:84` | login: check_password_hash; on success session['user_id'] is set |
| A-E05 | A-R01 | observed | `sources/flaskr/flaskr/auth.py:19` | login_required redirects anonymous users to auth.login |
| A-E06 | A-R01 | observed | `sources/flaskr/flaskr/blog.py:16` | index lists every post, newest first, with the author's username; no login needed |
| A-E07 | A-R01 | observed | `sources/flaskr/flaskr/blog.py:60` | create post: login required, title required |
| A-E08 | A-R01 | observed | `sources/flaskr/flaskr/blog.py:28` | get_post: 404 when the post does not exist, 403 when the current user is not the author |
| A-E09 | A-R01 | observed | `sources/flaskr/flaskr/blog.py:86` | update post: login required, author only, title required |
| A-E10 | A-R01 | observed | `sources/flaskr/flaskr/blog.py:113` | delete post: POST only, login required, author only |
| A-E11 | A-R01 | observed | `sources/flaskr/flaskr/auth.py:112` | logout clears the session |
| A-E12 | A-R01 | observed | `mixer/sources/A-flaskr/security-audit.json` | security_audit.py confirmed: literal SECRET_KEY 'dev' at flaskr/__init__.py:11 (overridden by config.py when present) |

## Features

### A-F01 Register an account

- **Evidence:** A-E01, A-E03
- **Description:** Create an account with a username and password.
- **Observed behaviour:** POST /auth/register with username and password; redirects to the login page; a taken username shows an error.
- **Business logic:** Both fields required; usernames unique; password stored as a werkzeug hash.
- **Data requirements:** ['user(username, password)']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### A-F02 Log in and log out

- **Evidence:** A-E04, A-E05, A-E11
- **Description:** Sign in with username and password; sign out.
- **Observed behaviour:** POST /auth/login sets session['user_id']; GET /auth/logout clears the session; protected pages redirect to /auth/login.
- **Business logic:** Wrong username or password shows 'Incorrect username.' / 'Incorrect password.'
- **Data requirements:** ['user']
- **Dependencies:** A-F01
- **Basis / confidence:** observed / high

### A-F03 Read all posts

- **Evidence:** A-E06
- **Description:** Everyone sees every post, newest first.
- **Observed behaviour:** GET / renders all posts with title, body, author and date.
- **Business logic:** No pagination; no login needed.
- **Data requirements:** ['post join user']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### A-F04 Write a post

- **Evidence:** A-E07
- **Description:** Signed-in users publish a post with a title and body.
- **Observed behaviour:** GET/POST /create; title required.
- **Business logic:** Author is the current user.
- **Data requirements:** ['post(title, body, author_id)']
- **Dependencies:** A-F02
- **Basis / confidence:** observed / high

### A-F05 Edit own post

- **Evidence:** A-E08, A-E09
- **Description:** The author can change a post's title and body.
- **Observed behaviour:** GET/POST /<id>/update; someone else's post answers 403, a missing one 404.
- **Business logic:** Author only; title required.
- **Data requirements:** ['post']
- **Dependencies:** A-F04
- **Basis / confidence:** observed / high

### A-F06 Delete own post

- **Evidence:** A-E08, A-E10
- **Description:** The author can delete a post.
- **Observed behaviour:** POST /<id>/delete; redirects to the index.
- **Business logic:** Author only; no confirmation step on the server.
- **Data requirements:** ['post']
- **Dependencies:** A-F04
- **Basis / confidence:** observed / high

## Data model

- `user`: id integer, username text, password text (A-E01)
- `post`: id integer, author_id integer, created timestamp, title text, body text (A-E02)

## Security notes

security_audit.py confirmed: literal SECRET_KEY 'dev' at flaskr/__init__.py:11 (overridden by config.py when present)

## Unknowns

- No password rules beyond 'required'
- No account deletion or password change

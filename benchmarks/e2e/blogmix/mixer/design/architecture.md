# BlogMix: architecture

The structured version is `architecture.json`; decisions D01-D07 are listed there and below.

## Architecture style
Modular monolith (Flask blueprints). Alternative considered: microservices, rejected: three small modules sharing one
user table gain nothing from separate services.

## Stack
Python 3.8+, Flask 3, SQLite through sqlite3, Jinja templates. A's code is adapted (BSD-3-Clause, notice kept); B's
follow logic is rebuilt (MIT, credited).

## Modules
auth (M01, M02) · blog (M03-M06, depends on auth) · social (M07-M09, depends on auth and blog).

### Feature dependency map
U01 <- U03 <- U05; U01 <- U04 <- U05.

## Data model
user(id, username unique, password) · post(id, author_id -> user.id, created, title, body) ·
follows(follower_id -> user.id, followed_id -> user.id, primary key (follower_id, followed_id), CHECK follower_id <> followed_id).

## Authentication and authorization
Session cookie holding user_id (D01). One role, member. Authors alone edit and delete their posts.

## API
Server-rendered routes listed in architecture.json; /feed, /follow/<username>, /unfollow/<username> are new (V2).

## Navigation
/ all posts · /feed the feed · /auth/login, /auth/register.

## Design system
A's minimal stylesheet and templates, with a Feed link and Follow / Unfollow buttons on each post's author.

## Configuration
BLOGMIX_SECRET_KEY from the environment (D07); the database in the instance folder.

## Error handling
403 for someone else's post, 404 for a missing post or user, 400 for following yourself.

## Roadmap
V1 accounts and posts (adapt A) · V2 follows and the feed (rebuild B) · later: M10 profiles and counts.

## Decisions
D01-D07 in architecture.json, from compat/resolutions.json and the security findings.

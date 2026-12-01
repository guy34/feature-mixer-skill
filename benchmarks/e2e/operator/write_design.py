"""Design phase write-up for the e2e run: merge plan, PRD, architecture (md + json), migration plan."""
import json, os
M = "mixer"; D = os.path.join(M, "design")
U = [
 {"id": "U01", "name": "Accounts", "menu_ids": ["M01", "M02"], "source_features": ["A-F01", "A-F02"],
  "evidence": ["A-E01", "A-E03", "A-E04", "A-E05", "A-E11"], "merge_type": "unique",
  "rationale": "Only A's accounts are in the studied slices; B's accounts were read only to compare (D01, D03).",
  "behaviour": "Register with a unique username and a password (stored as a werkzeug hash); log in to a session cookie; log out; pages that need a login redirect to /auth/login.",
  "depends_on": [], "compatibility": "resolved", "validation": "untested"},
 {"id": "U02", "name": "Read all posts", "menu_ids": ["M03"], "source_features": ["A-F03"], "evidence": ["A-E06"],
  "merge_type": "similar", "rationale": "A's public list chosen over B's login-only explore page (M11 dropped, D02).",
  "behaviour": "GET / lists every post newest first with author and date, without a login.",
  "depends_on": [], "compatibility": "resolved", "validation": "untested"},
 {"id": "U03", "name": "Write, edit and delete own posts", "menu_ids": ["M04", "M05", "M06"],
  "source_features": ["A-F04", "A-F05", "A-F06"], "evidence": ["A-E07", "A-E08", "A-E09", "A-E10"],
  "merge_type": "unique", "rationale": "A's post editing, unchanged in behaviour.",
  "behaviour": "Signed-in users create posts (title required); only the author may edit or delete a post (403 otherwise, 404 when missing).",
  "depends_on": ["U01"], "compatibility": "compatible", "validation": "untested"},
 {"id": "U04", "name": "Follow and unfollow", "menu_ids": ["M07", "M08"], "source_features": ["B-F01", "B-F02"],
  "evidence": ["B-E01", "B-E03", "B-E05", "B-E06"], "merge_type": "unique",
  "rationale": "B's follow model rebuilt on A's sqlite3 data access (D05).",
  "behaviour": "POST /follow/<username> and /unfollow/<username>, login required; following yourself is refused; following twice or unfollowing someone you do not follow changes nothing; an unknown username answers 404.",
  "improvements": "Unknown user answers 404 instead of B's flash-and-redirect, so the boundary is testable.",
  "depends_on": ["U01"], "compatibility": "adaptable", "validation": "untested"},
 {"id": "U05", "name": "Feed of followed posts", "menu_ids": ["M09"], "source_features": ["B-F03"],
  "evidence": ["B-E04", "B-E07"], "merge_type": "unique",
  "rationale": "B's following_posts() rebuilt as SQL; served at /feed because / stays A's public list (D02).",
  "behaviour": "GET /feed, login required: posts by people the user follows and the user's own, newest first.",
  "depends_on": ["U01", "U03", "U04"], "compatibility": "resolved", "validation": "untested"}]
json.dump({"unified_features": U}, open(os.path.join(M, "merge-plan.json"), "w"), indent=1)

arch = {
 "style": {"selected": "modular-monolith", "drivers": ["one small team", "one database", "server-rendered pages"],
           "alternatives": [{"style": "microservices", "rejected_because": "three small modules sharing one user table gain nothing from separate services"}],
           "reason": "Both sources are Flask monoliths with blueprints; the merged app keeps that shape."},
 "stack": {"backend": "Python 3.8+, Flask 3", "database": "SQLite (sqlite3)", "templates": "Jinja",
           "reasons": {"backend": "both sources are Flask; A's code is adapted (BSD-3-Clause)",
                       "database": "A's raw sqlite3 access kept (D05); no ORM dependency added"}},
 "modules": [
  {"name": "auth", "responsibility": "accounts, sessions, login_required", "features": ["M01", "M02"], "depends_on": [], "owns_entities": ["user"]},
  {"name": "blog", "responsibility": "posts: list, create, edit, delete", "features": ["M03", "M04", "M05", "M06"], "depends_on": ["auth"], "owns_entities": ["post"]},
  {"name": "social", "responsibility": "follow, unfollow, feed", "features": ["M07", "M08", "M09"], "depends_on": ["auth", "blog"], "owns_entities": ["follows"]}],
 "entities": [
  {"name": "user", "merged_from": ["A:user", "B:user"], "primary_key": "id integer",
   "fields": [{"name": "id", "type": "integer", "from": ["A:user.id", "B:user.id"]}, {"name": "username", "type": "text", "from": ["A:user.username", "B:user.username"]},
              {"name": "password", "type": "text", "from": ["A:user.password", "B:user.password_hash"]}],
   "notes": "B's email, about_me, last_seen, message and token fields not carried over (D03)"},
  {"name": "post", "merged_from": ["A:post", "B:post"], "primary_key": "id integer",
   "fields": [{"name": "id", "type": "integer"}, {"name": "author_id", "type": "integer", "from": ["A:post.author_id", "B:post.user_id"]},
              {"name": "created", "type": "timestamp", "from": ["A:post.created", "B:post.timestamp"]}, {"name": "title", "type": "text", "from": ["A:post.title"]},
              {"name": "body", "type": "text", "from": ["A:post.body", "B:post.body"]}],
   "notes": "imported B posts get a title computed from the body (design/migrations/0002_post)"},
  {"name": "follows", "merged_from": ["B:followers"], "primary_key": "(follower_id, followed_id)",
   "fields": [{"name": "follower_id", "type": "integer", "from": ["B:followers.follower_id"]}, {"name": "followed_id", "type": "integer", "from": ["B:followers.followed_id"]}],
   "notes": "both columns reference user.id with ON DELETE CASCADE; a CHECK forbids following yourself"}],
 "auth": {"method": "username and password", "session": "Flask signed session cookie (session['user_id'])", "roles": ["member"],
          "permissions": {"member": ["post", "edit own posts", "delete own posts", "follow", "unfollow", "read feed"]}},
 "api": [{"method": "GET", "path": "/", "module": "blog"}, {"method": "GET", "path": "/create", "module": "blog"}, {"method": "POST", "path": "/create", "module": "blog"},
         {"method": "GET", "path": "/<id>/update", "module": "blog"}, {"method": "POST", "path": "/<id>/update", "module": "blog"}, {"method": "POST", "path": "/<id>/delete", "module": "blog"},
         {"method": "GET", "path": "/auth/register", "module": "auth"}, {"method": "POST", "path": "/auth/register", "module": "auth"}, {"method": "GET", "path": "/auth/login", "module": "auth"},
         {"method": "POST", "path": "/auth/login", "module": "auth"}, {"method": "GET", "path": "/auth/logout", "module": "auth"},
         {"method": "POST", "path": "/follow/<username>", "module": "social"}, {"method": "POST", "path": "/unfollow/<username>", "module": "social"}, {"method": "GET", "path": "/feed", "module": "social"}],
 "navigation": [{"route": "/", "screen": "all posts", "module": "blog"}, {"route": "/feed", "screen": "feed", "module": "social"}],
 "configuration": {"SECRET_KEY": "from the environment (BLOGMIX_SECRET_KEY); the app refuses to start without one outside testing", "DATABASE": "instance/blogmix.sqlite"},
 "slices": [{"id": "V1", "name": "accounts and posts (adapted from A)", "features": ["M01", "M02", "M03", "M04", "M05", "M06"], "status": "pending"},
            {"id": "V2", "name": "follows and the feed (rebuilt from B)", "features": ["M07", "M08", "M09"], "status": "pending"}],
 "decisions": [
  {"id": "D01", "decision": "One auth mechanism: A's session cookie with werkzeug hashes", "reason": "B's tokens belong to its API, which is not kept"},
  {"id": "D02", "decision": "/ stays the public list of all posts; the feed is /feed", "reason": "keeps A's public reading and B's feed"},
  {"id": "D03", "decision": "One user table, A's", "reason": "B's extra fields serve features not kept"},
  {"id": "D04", "decision": "One post table, A's; B's timestamp is created, user_id is author_id; imported posts get a title from the body", "reason": "the same data with other names; A requires a title"},
  {"id": "D05", "decision": "Raw sqlite3 access, no ORM", "reason": "A's code is adapted; B's two queries are rewritten as SQL"},
  {"id": "D06", "decision": "Declare click and werkzeug directly", "reason": "the app imports them; they should not arrive only through flask"},
  {"id": "D07", "decision": "SECRET_KEY comes from the environment, no literal fallback", "reason": "both sources had a confirmed hard-coded or fallback secret"}]}
json.dump(arch, open(os.path.join(D, "architecture.json"), "w"), indent=1)

open(os.path.join(D, "prd.md"), "w").write("""# BlogMix: product requirements

Status: draft for the architecture approval · Sources: A Flaskr, B Microblog

## Problem
A small writing group wants to publish posts and keep up with the members they care about, without a large
social platform.

## Users
Members of the group (one role, member). Visitors can read posts without an account.

## Core loop
Read posts, follow the people you like, write your own, check your feed.

## Features
U01 Accounts (M01, M02) · U02 Read all posts (M03) · U03 Write, edit and delete own posts (M04-M06) ·
U04 Follow and unfollow (M07, M08) · U05 Feed (M09). Behaviour and evidence: `merge-plan.json`.

## User journeys
1. A visitor reads / and registers. 2. The member logs in and writes a post. 3. They follow another member
from that member's post. 4. /feed shows that member's posts and their own; after unfollowing, only their own.

## Acceptance criteria
- Anonymous requests to /create, /<id>/update, /<id>/delete, /follow/<u>, /unfollow/<u>, /feed are sent to /auth/login.
- Only the author can edit or delete a post (403 otherwise; 404 for a missing post).
- Following yourself is refused (400); following twice and unfollowing twice change nothing; an unknown user is 404.
- /feed lists followed members' posts and the member's own, newest first, and nothing else.
- / lists every post without a login.

## Non-functional requirements
SQLite, Python 3.8+, no network at run time. The secret key comes from the environment.

## Out of scope
Profiles and follower counts (M10, deferred), messages, notifications, search, translation, the REST API, email.

## Open questions
None blocking. Importing existing Microblog data is optional (design/migration-plan.md).
""")

open(os.path.join(D, "architecture.md"), "w").write("""# BlogMix: architecture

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
""")

open(os.path.join(D, "migration-plan.md"), "w").write("""# BlogMix: migration plan

Status: approved with the architecture · Source of risks: `compat/compatibility-report.md` (no migration listed after
the decisions) and the import plans below.

Nothing in this plan runs without the user's explicit approval (action `migration`).

## Steps

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | user, post, follows | create the schema (schema.sql) on an empty database | low | none (empty) | with the architecture |
| optional import 0001_user | user | Microblog users into user; password_hash -> password; email, about_me, last_seen, message and token fields archived | medium | none: archived in _fm_archive_user; users without a password hash are quarantined in _fm_rejected_user and must reset | not requested |
| optional import 0002_post | post | Microblog posts into post; timestamp -> created, user_id -> author_id, title computed from the body, language archived | low | none: archived | not requested |

Both import plans were verified by `plan_migration.py --verify` on a throw-away SQLite database (generated rows,
up, row and value checks, down refused after a new row, down restored byte for byte): `design/migrations/*.json`.

## Before running
- Backup: copy the database file; restore by copying it back.
- Dry run: run the import on a copy, compare counts (migrated + quarantined = source rows).
- Checks: no post without an author; no follows row pointing at a missing user.

## Existing data
BlogMix starts with an empty database. No Flaskr or Microblog data is imported in this run.

## Rollback
Each import has a down script that restores the table from the copy it keeps, and refuses if rows were added since.

## If a step fails part-way
1. Stop. 2. Record which steps completed. 3. Restore from the backup or run that step's down script.
4. Compare counts with those recorded before. 5. Tell the user; continue only with a new approval.

## Result
Not run: no data to import in this run.
""")
print("design written")

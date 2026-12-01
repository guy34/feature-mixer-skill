"""ArticleMix design write-up: architecture.json, prd.md, architecture.md, migration-plan.md."""
import json
import os
import sys

M = sys.argv[1]
D = os.path.join(M, "design")
API = [("POST", "/api/login", "sessions"), ("POST", "/api/logout", "sessions"), ("GET", "/api/me", "sessions"),
       ("GET", "/api/articles", "articles"), ("GET", "/api/articles/:slug", "articles"),
       ("POST", "/api/articles", "articles"), ("PUT", "/api/articles/:slug", "articles"),
       ("DELETE", "/api/articles/:slug", "articles"), ("GET", "/api/articles/:slug/comments", "comments"),
       ("POST", "/api/articles/:slug/comments", "comments"), ("DELETE", "/api/articles/:slug/comments/:id", "comments")]
arch = {
    "style": {"selected": "modular-monolith", "drivers": ["one small team", "one SQLite database", "a JSON API"],
              "alternatives": [{"style": "microservices", "fit": "poor", "reason": "three small modules and one database"},
                               {"style": "service-oriented", "fit": "poor", "reason": "no second team or deployable to separate"}],
              "reason": "Both sources are single Express processes; the merged app is one too."},
    "stack": {"backend": "Node.js 22+, Express 4, express-session", "database": "SQLite through node:sqlite",
              "reasons": {"backend": "both sources are Express", "database": "Prisma's engines cannot be downloaded here; node:sqlite needs no package"}},
    "modules": [
        {"name": "sessions", "responsibility": "members, sign-in, sign-out, the guard", "features": ["M01", "M02", "M03"], "depends_on": [], "owns_entities": ["member"]},
        {"name": "articles", "responsibility": "list, read, write, edit, delete", "features": ["M04", "M05", "M06", "M07", "M08"], "depends_on": ["sessions"], "owns_entities": ["article"]},
        {"name": "comments", "responsibility": "read, add, delete", "features": ["M09", "M10", "M11"], "depends_on": ["sessions", "articles"], "owns_entities": ["comment"]}],
    "entities": [
        {"name": "member", "merged_from": ["A:users (in memory)"], "primary_key": "id integer",
         "fields": [{"name": "id", "type": "integer"}, {"name": "username", "type": "text", "from": ["A:users.name"]},
                    {"name": "salt", "type": "text", "from": ["A:users.salt"]}, {"name": "hash", "type": "text", "from": ["A:users.hash"]}],
         "notes": "A kept users in an object in code; here they are rows"},
        {"name": "article", "merged_from": ["B:Article"], "primary_key": "id integer",
         "fields": [{"name": n, "type": t, "from": [f"B:Article.{s}"]} for n, t, s in
                    (("id", "integer", "id"), ("slug", "text", "slug"), ("title", "text", "title"), ("description", "text", "description"),
                     ("body", "text", "body"), ("created_at", "timestamp", "createdAt"), ("updated_at", "timestamp", "updatedAt"),
                     ("author_id", "integer", "authorId"))]},
        {"name": "comment", "merged_from": ["B:Comment"], "primary_key": "id integer",
         "fields": [{"name": n, "type": t, "from": [f"B:Comment.{s}"]} for n, t, s in
                    (("id", "integer", "id"), ("body", "text", "body"), ("created_at", "timestamp", "createdAt"),
                     ("article_id", "integer", "articleId"), ("author_id", "integer", "authorId"))],
         "notes": "B's updatedAt is not kept: comments are not edited"}],
    "auth": {"method": "username and password", "session": "express-session cookie, regenerated on sign-in",
             "roles": ["member"], "permissions": {"member": ["write articles", "edit and delete own articles", "comment", "delete own comments"]}},
    "api": [{"method": m, "path": p, "module": mod} for m, p, mod in API],
    "navigation": [],
    "configuration": {"ARTICLEMIX_SESSION_SECRET": "required (D03)", "ARTICLEMIX_DB": "SQLite file, default data/articlemix.db"},
    "slices": [{"id": "V1", "name": "sessions (adapted from A)", "features": ["M01", "M02", "M03"], "status": "pending"},
               {"id": "V2", "name": "articles and comments (rebuilt from B)", "features": ["M04", "M05", "M06", "M07", "M08", "M09", "M10", "M11"], "status": "pending"}],
    "decisions": [
        {"id": "D01", "decision": "One auth mechanism: A's session cookie with salted pbkdf2 hashes", "reason": "B's JWT is not needed for one web client"},
        {"id": "D02", "decision": "Declare express and express-session; node:crypto pbkdf2 instead of pbkdf2-password", "reason": "A's packages lived in the Express repository's root manifest"},
        {"id": "D03", "decision": "The session secret comes from ARTICLEMIX_SESSION_SECRET; no literal fallback", "reason": "A's secret was a literal; B's JWT secret fell back to one"},
        {"id": "D04", "decision": "Members are added with npm run add-member; no user or password in code", "reason": "A's demo user and password were literals"},
        {"id": "D05", "decision": "Deleting someone else's comment answers 403, a comment of another article 404", "reason": "B answered 404 for both and ignored the slug"},
        {"id": "D06", "decision": "SQLite through node:sqlite", "reason": "Prisma's engine binaries cannot be downloaded in this environment"}]}
json.dump(arch, open(os.path.join(D, "architecture.json"), "w"), indent=1)

open(os.path.join(D, "prd.md"), "w").write("""# ArticleMix: product requirements

Status: for the architecture approval · Sources: A Express auth example, B RealWorld Node/Express

## Problem
A small team wants one place to publish articles and discuss them, open to read, members-only to write.

## Users
Members (one role); anyone may read.

## Core loop
Sign in, write an article, read others', comment, tidy up your own.

## Features
U01 Member sessions (M01-M03) · U02 Read articles (M04, M05) · U03 Write, edit and delete own articles (M06-M08) ·
U04 Comments (M09-M11). Behaviour and evidence: `merge-plan.json`.

## User journeys
1. A member signs in and publishes an article. 2. Another member reads it and comments. 3. The first member edits the
title (the slug changes) and deletes a comment of theirs. 4. Strangers can read everything but change nothing.

## Acceptance criteria
- Without a session, every POST, PUT and DELETE except /api/login answers 401.
- Wrong username or password answers 401 and sets no session; a successful sign-in regenerates the session.
- An article needs a title, a description and a body (422 otherwise); its slug is unique.
- Only the author edits or deletes an article (403 otherwise; 404 when missing); deleting it deletes its comments.
- Only the author deletes a comment (403 otherwise); a comment id that belongs to another article is 404.

## Non-functional requirements
Node 22+, no build step, no network at run time; the secret from the environment.

## Out of scope
Registration, profiles, follows, favorites, tags.

## Open questions
None blocking.
""")

open(os.path.join(D, "architecture.md"), "w").write("""# ArticleMix: architecture

The structured version is `architecture.json`; decisions D01-D06 are there and below.

## Architecture style
Modular monolith (one Express app, three routers). Alternatives considered: microservices and serverless, both poor for
three small modules sharing one database and a session store.

## Stack
Node.js 22+, Express 4, express-session, SQLite through node:sqlite (D06). A's code is adapted (MIT); B's rules are
rebuilt in JavaScript (B's licence is declared MIT in package.json without a licence file; nothing of it is copied).

## Modules
sessions (M01-M03) · articles (M04-M08, depends on sessions) · comments (M09-M11, depends on sessions and articles).

### Feature dependency map
U01 <- U03; U02 <- U04; U01 <- U04.

## Data model
member(id, username unique, salt, hash) · article(id, slug unique, title, description, body, created_at, updated_at,
author_id -> member cascade) · comment(id, body, created_at, article_id -> article cascade, author_id -> member cascade).
Source of truth: `design/schema/schema.sql`.

## Authentication and authorization
Session cookie (D01); sign-in regenerates the session; the guard answers 401. Authors alone change their own articles
and comments (D05).

## API
Eleven JSON routes under /api (architecture.json).

## Navigation
None: a JSON API.

## Design system
None: a JSON API.

## Configuration
ARTICLEMIX_SESSION_SECRET (required), ARTICLEMIX_DB.

## Error handling
JSON errors: 401 strangers, 403 not yours, 404 missing, 422 invalid, with {errors: {field: [messages]}} as in B.

## Roadmap
V1 sessions (adapt A) · V2 articles and comments (rebuild B).

## Decisions
D01-D06 in architecture.json.
""")

open(os.path.join(D, "migration-plan.md"), "w").write("""# ArticleMix: migration plan

Status: approved with the architecture · Risks from `compat/compatibility-report.md` (no migration listed) and the
import plan below. Nothing here runs without the user's explicit approval (action `migration`).

## Steps

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | member, article, comment | create the schema on an empty database | low | none (empty) | with the architecture |
| optional import 0001_article | article | RealWorld articles; createdAt, updatedAt, authorId renamed | medium | none; but authorId points at RealWorld's User: its users must first become members with the same ids, and their bcrypt hashes cannot become pbkdf2 hashes, so they would have to set new passwords | not requested |

`design/migrations/0001_article.json`: verified by `plan_migration.py --verify` on a throw-away SQLite database.

## Before running
Back up the database file; dry run on a copy; compare counts.

## Existing data
ArticleMix starts empty; nothing is imported in this run.

## Rollback
The import's down script restores the table from the copy it keeps; it refuses if rows were added since.

## If a step fails part-way
Stop, record the steps done, restore from the backup or run the down script, compare counts, tell the user.

## Result
Not run.
""")
print("design written")

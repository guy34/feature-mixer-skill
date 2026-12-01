# ArticleMix: architecture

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

# RealWorld Node/Express (B): reverse-engineering report

App id: B · Access: open-source · Licence: MIT (package.json; no licence file) · Code reuse: allowed
Coverage: partial · Size: M

## Summary

The RealWorld blogging API in TypeScript on Express and Prisma. The studied slice is articles and comments: who may write, edit and delete them, and the slug rules.

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| B-R01 | local-directory | sources/realworld | 2026-11-12 | gothinkster/node-express-realworld-example-app at 30b68e1; MIT declared in package.json, no licence file; slice: articles and comments |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| B-E01 | B-R01 | observed | `sources/realworld/src/prisma/migrations/20210924225358_initial/migration.sql:2` | Article table: id, slug (unique), title, description, body, createdAt, updatedAt, authorId -> User (cascade, migration.sql:90) |
| B-E02 | B-R01 | observed | `sources/realworld/src/prisma/migrations/20210924225358_initial/migration.sql:24` | Comment table: id, createdAt, updatedAt, body, articleId -> Article, authorId -> User (both cascade) |
| B-E03 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.controller.ts:30` | GET /api/articles, auth optional: paginated (offset, limit), filters tag, author, favorited |
| B-E04 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:162` | createArticle: title, description, body required (422); slug = slugify(title)-userId, must be unique |
| B-E05 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:241` | getArticle by slug: 404 when missing |
| B-E06 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:289` | updateArticle: 404 missing, 403 not the author; a new title gives a new slug, which must be unique |
| B-E07 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:385` | deleteArticle: 404 missing, 403 not the author |
| B-E08 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:416` | getCommentsByArticle by slug |
| B-E09 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:473` | addComment: body required (422); article found by slug |
| B-E10 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.service.ts:527` | deleteComment(id, userId): looks the comment up by id AND author, so someone else's comment is 404 (the 403 branch cannot run); the article slug in the URL is not checked |
| B-E11 | B-R01 | observed | `sources/realworld/src/app/routes/article/article.controller.ts:170` | POST/DELETE comments and POST/PUT/DELETE articles require auth (JWT) |
| B-E12 | B-R01 | observed | `mixer/sources/B-realworld/security-audit.json` | security_audit.py confirmed: JWT secret falls back to a literal (auth.ts:16, :21, token.utils.ts:4); potential: open CORS, container as root |

## Features

### B-F01 List articles

- **Evidence:** B-E03
- **Description:** Everyone lists articles, newest first, with filters.
- **Observed behaviour:** GET /api/articles?tag&author&favorited&offset&limit.
- **Business logic:** Auth optional (adds favorited/following flags).
- **Data requirements:** article join user
- **Dependencies:** none
- **Basis / confidence:** observed / high

### B-F02 Read an article

- **Evidence:** B-E05
- **Description:** Open one article by its slug.
- **Observed behaviour:** GET /api/articles/:slug; 404 when missing.
- **Business logic:** Slug is the public id.
- **Data requirements:** article
- **Dependencies:** none
- **Basis / confidence:** observed / high

### B-F03 Write an article

- **Evidence:** B-E04, B-E11
- **Description:** Signed-in users publish an article.
- **Observed behaviour:** POST /api/articles {title, description, body, tagList}.
- **Business logic:** Title, description and body required; slug from the title and the user id, unique.
- **Data requirements:** article(slug, title, description, body, authorId)
- **Dependencies:** none
- **Basis / confidence:** observed / high

### B-F04 Edit own article

- **Evidence:** B-E06
- **Description:** The author changes an article.
- **Observed behaviour:** PUT /api/articles/:slug.
- **Business logic:** 404 missing, 403 not the author; a new title gives a new slug.
- **Data requirements:** article
- **Dependencies:** B-F03
- **Basis / confidence:** observed / high

### B-F05 Delete own article

- **Evidence:** B-E07
- **Description:** The author deletes an article.
- **Observed behaviour:** DELETE /api/articles/:slug.
- **Business logic:** 404 missing, 403 not the author; comments go with it (cascade).
- **Data requirements:** article, comment
- **Dependencies:** B-F03
- **Basis / confidence:** observed / high

### B-F06 Read comments

- **Evidence:** B-E08
- **Description:** Everyone reads an article's comments.
- **Observed behaviour:** GET /api/articles/:slug/comments.
- **Business logic:** Newest first.
- **Data requirements:** comment join user
- **Dependencies:** B-F02
- **Basis / confidence:** observed / high

### B-F07 Comment on an article

- **Evidence:** B-E09, B-E11
- **Description:** Signed-in users comment.
- **Observed behaviour:** POST /api/articles/:slug/comments {body}.
- **Business logic:** Body required.
- **Data requirements:** comment(body, articleId, authorId)
- **Dependencies:** B-F02
- **Basis / confidence:** observed / high

### B-F08 Delete own comment

- **Evidence:** B-E10
- **Description:** The author deletes a comment.
- **Observed behaviour:** DELETE /api/articles/:slug/comments/:id.
- **Business logic:** Someone else's comment answers 404; the slug is not checked against the comment.
- **Data requirements:** comment
- **Dependencies:** B-F07
- **Basis / confidence:** observed / high

## Data model

- `Article`: id integer, slug text, title text, description text, body text, createdAt timestamp, updatedAt timestamp, authorId integer (B-E01)
- `Comment`: id integer, createdAt timestamp, updatedAt timestamp, body text, articleId integer, authorId integer (B-E02)

## Security notes

Confirmed (medium): the JWT secret falls back to a literal when the environment variable is missing (B-E12).

## Unknowns

- Outside the slice, seen in intel.json, not studied: favorites, follows, profiles, tags, user accounts

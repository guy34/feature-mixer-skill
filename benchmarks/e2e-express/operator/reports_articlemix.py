"""ArticleMix recon write-up: A Express auth example, B RealWorld Node/Express (slice: articles, comments)."""
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from report_lib import TODAY, ev, feat, write_all  # noqa: E402

A = {"app": {"id": "A", "name": "Express auth example"}, "coverage": "complete", "size": "S",
     "sources_used": [{"ref": "A-R01", "kind": "local-directory", "location": "sources/expressauth", "accessed": TODAY,
                       "notes": "expressjs/express examples/auth at 43fca52, MIT (LICENSE copied from the repo root)"}],
     "evidence": [
         ev("A", 1, "sources/expressauth/index.js:60", "authenticate(): looks the user up, hashes the posted password with the stored salt (pbkdf2-password) and compares"),
         ev("A", 2, "sources/expressauth/index.js:75", "restrict(): signed-in sessions pass; others get 'Access denied!' and a redirect to /login"),
         ev("A", 3, "sources/expressauth/index.js:104", "POST /login: on success regenerates the session (against fixation) and stores the user; on failure redirects to /login with an error"),
         ev("A", 4, "sources/expressauth/index.js:92", "GET /logout destroys the session and redirects to /"),
         ev("A", 5, "sources/expressauth/index.js:88", "GET /restricted behind restrict()"),
         ev("A", 6, "sources/expressauth/index.js:29", "flash messages: session.error / session.success shown once, then cleared"),
         ev("A", 7, "sources/expressauth/index.js:44", "users live in a placeholder in-memory object with one user (tj / foobar)"),
         ev("A", 8, "mixer/sources/A-expressauth/security-audit.json", "security_audit.py confirmed (high): literal session secret at index.js:25 and a literal demo password at index.js:50")],
     "stack": {"backend": ["Node.js", "Express", "express-session", "pbkdf2-password", "EJS"], "database": ["none (in memory)"], "basis": "observed"},
     "architecture": {"backend": "one Express file with session middleware and EJS views", "evidence": ["A-E02", "A-E03"], "basis": "observed"},
     "features": [
         feat("A", 1, "Sign in", "Sign in with a username and password.", ["A-E01", "A-E03"],
              "POST /login with username and password; success regenerates the session and redirects; failure shows an error on /login.",
              "Password checked against a salted pbkdf2 hash; the session is regenerated on success.", "user(name, salt, hash)"),
         feat("A", 2, "Sign out", "End the session.", ["A-E04"], "GET /logout destroys the session and redirects to /.",
              "Session destroyed, not just cleared.", "session", depends=["A-F01"]),
         feat("A", 3, "Members-only pages", "Pages only signed-in users can open.", ["A-E02", "A-E05", "A-E06"],
              "GET /restricted: signed in, the page; otherwise a redirect to /login with 'Access denied!'.",
              "One middleware guards any route it is put in front of.", "session.user", depends=["A-F01"])],
     "entities": [],
     "auth": {"mechanism": "express-session cookie; pbkdf2 password hashes", "evidence": ["A-E01", "A-E03"], "basis": "observed"},
     "unknowns": ["No registration: the one user is created in code (A-E07)"],
     "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "views"], "files_read": 3, "modules_skipped": []}}

B = {"app": {"id": "B", "name": "RealWorld Node/Express"}, "coverage": "partial", "size": "M",
     "sources_used": [{"ref": "B-R01", "kind": "local-directory", "location": "sources/realworld", "accessed": TODAY,
                       "notes": "gothinkster/node-express-realworld-example-app at 30b68e1; MIT declared in package.json, no licence file; slice: articles and comments"}],
     "evidence": [
         ev("B", 1, "sources/realworld/src/prisma/migrations/20210924225358_initial/migration.sql:2", "Article table: id, slug (unique), title, description, body, createdAt, updatedAt, authorId -> User (cascade, migration.sql:90)"),
         ev("B", 2, "sources/realworld/src/prisma/migrations/20210924225358_initial/migration.sql:24", "Comment table: id, createdAt, updatedAt, body, articleId -> Article, authorId -> User (both cascade)"),
         ev("B", 3, "sources/realworld/src/app/routes/article/article.controller.ts:30", "GET /api/articles, auth optional: paginated (offset, limit), filters tag, author, favorited"),
         ev("B", 4, "sources/realworld/src/app/routes/article/article.service.ts:162", "createArticle: title, description, body required (422); slug = slugify(title)-userId, must be unique"),
         ev("B", 5, "sources/realworld/src/app/routes/article/article.service.ts:241", "getArticle by slug: 404 when missing"),
         ev("B", 6, "sources/realworld/src/app/routes/article/article.service.ts:289", "updateArticle: 404 missing, 403 not the author; a new title gives a new slug, which must be unique"),
         ev("B", 7, "sources/realworld/src/app/routes/article/article.service.ts:385", "deleteArticle: 404 missing, 403 not the author"),
         ev("B", 8, "sources/realworld/src/app/routes/article/article.service.ts:416", "getCommentsByArticle by slug"),
         ev("B", 9, "sources/realworld/src/app/routes/article/article.service.ts:473", "addComment: body required (422); article found by slug"),
         ev("B", 10, "sources/realworld/src/app/routes/article/article.service.ts:527", "deleteComment(id, userId): looks the comment up by id AND author, so someone else's comment is 404 (the 403 branch cannot run); the article slug in the URL is not checked"),
         ev("B", 11, "sources/realworld/src/app/routes/article/article.controller.ts:170", "POST/DELETE comments and POST/PUT/DELETE articles require auth (JWT)"),
         ev("B", 12, "mixer/sources/B-realworld/security-audit.json", "security_audit.py confirmed: JWT secret falls back to a literal (auth.ts:16, :21, token.utils.ts:4); potential: open CORS, container as root")],
     "stack": {"backend": ["Node.js", "TypeScript", "Express", "Prisma", "JWT"], "database": ["PostgreSQL (Prisma)"], "basis": "observed"},
     "architecture": {"backend": "Express routers per resource (controller, service, mapper), Prisma client, JWT auth middleware", "evidence": ["B-E03", "B-E11"], "basis": "observed"},
     "features": [
         feat("B", 1, "List articles", "Everyone lists articles, newest first, with filters.", ["B-E03"],
              "GET /api/articles?tag&author&favorited&offset&limit.", "Auth optional (adds favorited/following flags).", "article join user"),
         feat("B", 2, "Read an article", "Open one article by its slug.", ["B-E05"], "GET /api/articles/:slug; 404 when missing.",
              "Slug is the public id.", "article"),
         feat("B", 3, "Write an article", "Signed-in users publish an article.", ["B-E04", "B-E11"],
              "POST /api/articles {title, description, body, tagList}.", "Title, description and body required; slug from the title and the user id, unique.", "article(slug, title, description, body, authorId)"),
         feat("B", 4, "Edit own article", "The author changes an article.", ["B-E06"], "PUT /api/articles/:slug.",
              "404 missing, 403 not the author; a new title gives a new slug.", "article", depends=["B-F03"]),
         feat("B", 5, "Delete own article", "The author deletes an article.", ["B-E07"], "DELETE /api/articles/:slug.",
              "404 missing, 403 not the author; comments go with it (cascade).", "article, comment", depends=["B-F03"]),
         feat("B", 6, "Read comments", "Everyone reads an article's comments.", ["B-E08"], "GET /api/articles/:slug/comments.",
              "Newest first.", "comment join user", depends=["B-F02"]),
         feat("B", 7, "Comment on an article", "Signed-in users comment.", ["B-E09", "B-E11"], "POST /api/articles/:slug/comments {body}.",
              "Body required.", "comment(body, articleId, authorId)", depends=["B-F02"]),
         feat("B", 8, "Delete own comment", "The author deletes a comment.", ["B-E10"], "DELETE /api/articles/:slug/comments/:id.",
              "Someone else's comment answers 404; the slug is not checked against the comment.", "comment", depends=["B-F07"])],
     "entities": [{"name": "Article", "fields": ["id", "slug", "title", "description", "body", "createdAt", "updatedAt", "authorId"], "evidence": ["B-E01"], "basis": "observed"},
                  {"name": "Comment", "fields": ["id", "createdAt", "updatedAt", "body", "articleId", "authorId"], "evidence": ["B-E02"], "basis": "observed"}],
     "auth": {"mechanism": "JWT bearer token (express-jwt), required or optional per route", "evidence": ["B-E11"], "basis": "observed"},
     "unknowns": ["Outside the slice, seen in intel.json, not studied: favorites, follows, profiles, tags, user accounts"],
     "coverage_detail": {"index": "index.json", "modules_analysed": ["(root)", "src", "src/app", "src/prisma"], "files_read": 5,
                         "modules_skipped": [{"module": "e2e", "reason": "Postman collection: not code"},
                                             {"module": "src/assets", "reason": "static files"},
                                             {"module": "src/tests", "reason": "the source's own tests (Jest + Prisma mock): not run"}]}}

A_MODS = {"(root)": ("index.js, the whole app: session setup, flash messages, authenticate, restrict, five routes.",
                     [("A-F01..A-F03", "index.js", "A-E01..A-E07")]),
          "views": ("EJS views: login form, header and footer.", [("A-F01 sign-in form", "views/login.ejs", "")])}
B_MODS = {"(root)": ("package.json (MIT, Express, Prisma, express-jwt), Dockerfile, README.", [("(stack only)", "package.json", "")]),
          "src": ("main.ts: Express app, CORS, routes under /api, error handler.", [("(app setup)", "src/main.ts", "B-E12 context")]),
          "src/app": ("routes/article: controller (routes, auth per route), service (rules), mappers; other routers out of the slice.",
                      [("B-F01..B-F08", "src/app/routes/article/article.controller.ts, article.service.ts", "B-E03..B-E11")]),
          "src/prisma": ("schema.prisma and four migrations (initial, implicit tags, image default, index renames).",
                         [("data model", "src/prisma/migrations/*/migration.sql", "B-E01, B-E02")])}

write_all(sys.argv[1], [
    ("A-expressauth", A, "open-source", "MIT", "Express's own auth example: one user signs in with a salted pbkdf2 password into a session; one page is members-only. No database.",
     "Confirmed (high): the session secret and the demo password are literals in index.js (A-E08).", A_MODS),
    ("B-realworld", B, "open-source", "MIT (package.json; no licence file)", "The RealWorld blogging API in TypeScript on Express and Prisma. The studied slice is articles and comments: who may write, edit and delete them, and the slug rules.",
     "Confirmed (medium): the JWT secret falls back to a literal when the environment variable is missing (B-E12).", B_MODS)])

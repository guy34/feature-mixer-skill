# Traceability

verified 4, failing 0, implemented-unverified 0, planned 0, untraceable 0. Verified run: 20261111T191616396376Z-57d915.

| feature | status | source (code / docs) | changes | tests passed | gaps |
|---|---|---|---|---|---|
| U01 Member sessions | verified | 6 / 0 | 15 | 6/6 | - |
| U02 Read articles | verified | 2 / 0 | 8 | 4/4 | - |
| U03 Write, edit and delete own articles | verified | 4 / 0 | 8 | 5/5 | - |
| U04 Comments | verified | 4 / 0 | 8 | 4/4 | - |

## Chains

- **U01 Member sessions**
  - requirement: POST /api/login {username, password} checks a salted pbkdf2 hash and regenerates the session; POST /api/logout destroys it; member-only routes answer 401 to strangers.
  - source: A:A-F01 sources/expressauth/index.js:60, sources/expressauth/index.js:104; A:A-F02 sources/expressauth/index.js:92; A:A-F03 sources/expressauth/index.js:75, sources/expressauth/index.js:88, sources/expressauth/index.js:29
  - modifications: P01 add LICENSE-express.txt (applied); P01 add NOTICE (applied); P01 add db/schema.sql (applied); P01 add package-lock.json (applied); P01 add package.json (applied); P01 add scripts/add-member.js (applied); P01 add src/app.js (applied); P01 add src/db.js (applied); P01 add src/passwords.js (applied); P01 add src/server.js (applied); P01 add src/sessions.js (applied); P01 add test/helpers.js (applied); P01 add test/sessions.test.js (applied); P03 add .env.example (applied); P03 add README.md (applied)
  - tests and results: sign in, see who I am, sign out=passed; wrong username or password: 401 and no session=passed; sign-in regenerates the session id=passed; passwords are stored salted and hashed=passed; no session secret: the app refuses to start=passed; journey: sign in, publish, read and comment, edit, tidy up, strangers read only=passed
- **U02 Read articles**
  - requirement: GET /api/articles?author&offset&limit lists newest first; GET /api/articles/:slug, 404 when missing; no login needed.
  - source: B:B-F01 sources/realworld/src/app/routes/article/article.controller.ts:30; B:B-F02 sources/realworld/src/app/routes/article/article.service.ts:241
  - modifications: P02 modify src/app.js (applied); P02 add src/articles.js (applied); P02 add src/comments.js (applied); P02 add test/articles.test.js (applied); P02 add test/comments.test.js (applied); P02 add test/journey.test.js (applied); P03 add .env.example (applied); P03 add README.md (applied)
  - tests and results: strangers read but cannot write=passed; list newest first, filter by author, page=passed; missing article is 404=passed; journey: sign in, publish, read and comment, edit, tidy up, strangers read only=passed
- **U03 Write, edit and delete own articles**
  - requirement: Members create articles (title, description, body required, 422 otherwise; slug from title and author id, unique); only the author edits (a new title gives a new slug) or deletes (comments go too); 403 for others, 404 when missing.
  - source: B:B-F03 sources/realworld/src/app/routes/article/article.service.ts:162, sources/realworld/src/app/routes/article/article.controller.ts:170; B:B-F04 sources/realworld/src/app/routes/article/article.service.ts:289; B:B-F05 sources/realworld/src/app/routes/article/article.service.ts:385
  - modifications: P02 modify src/app.js (applied); P02 add src/articles.js (applied); P02 add src/comments.js (applied); P02 add test/articles.test.js (applied); P02 add test/comments.test.js (applied); P02 add test/journey.test.js (applied); P03 add .env.example (applied); P03 add README.md (applied)
  - tests and results: write: required fields, slug from title and author, unique=passed; only the author edits or deletes; a new title gives a new slug=passed; missing article is 404=passed; strangers read but cannot write=passed; journey: sign in, publish, read and comment, edit, tidy up, strangers read only=passed
- **U04 Comments**
  - requirement: Everyone reads an article's comments; members comment (body required); only the author deletes a comment: someone else's answers 403, a comment of another article 404.
  - source: B:B-F06 sources/realworld/src/app/routes/article/article.service.ts:416; B:B-F07 sources/realworld/src/app/routes/article/article.service.ts:473, sources/realworld/src/app/routes/article/article.controller.ts:170; B:B-F08 sources/realworld/src/app/routes/article/article.service.ts:527
  - modifications: P02 modify src/app.js (applied); P02 add src/articles.js (applied); P02 add src/comments.js (applied); P02 add test/articles.test.js (applied); P02 add test/comments.test.js (applied); P02 add test/journey.test.js (applied); P03 add .env.example (applied); P03 add README.md (applied)
  - tests and results: everyone reads comments; members comment; body required=passed; someone else's comment is 403; a comment of another article is 404 (D05)=passed; deleting an article deletes its comments=passed; journey: sign in, publish, read and comment, edit, tidy up, strangers read only=passed

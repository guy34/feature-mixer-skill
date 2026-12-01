# ArticleMix

Members sign in, publish articles and comment; anyone can read. Express's session sign-in (examples/auth) with
the RealWorld app's article and comment rules, rebuilt on Node's built-in SQLite. Built by Feature Mixer; see NOTICE.

```bash
npm ci
export ARTICLEMIX_SESSION_SECRET="$(node -e "console.log(require('crypto').randomBytes(32).toString('hex'))")"
ARTICLEMIX_NEW_PASSWORD='choose-one' npm run add-member -- ann
npm start            # http://127.0.0.1:3000
npm test             # node:test; also writes test-results.xml
```

Configuration: `.env.example`. API: `POST /api/login`, `POST /api/logout`, `GET /api/me`, `GET|POST /api/articles`,
`GET|PUT|DELETE /api/articles/:slug`, `GET|POST /api/articles/:slug/comments`, `DELETE /api/articles/:slug/comments/:id`.
Needs Node 22 or later (node:sqlite).

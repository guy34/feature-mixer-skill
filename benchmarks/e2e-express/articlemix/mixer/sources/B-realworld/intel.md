# Repository intelligence: B

66 files, 39 code files, 37 symbols, 20 routes, 11 entities. Coverage complete: yes.

## Languages

| language | files | lines | how it was read |
|---|---|---|---|
| javascript | 1 | 3 | lexical |
| json | 12 | 10221 | not analysed |
| markdown | 1 | 74 | not analysed |
| other | 5 | 74 | not analysed |
| prisma | 1 | 56 | prisma-blocks |
| sql | 4 | 163 | ddl-parser |
| toml | 1 | 3 | not analysed |
| typescript | 38 | 2371 | lexical |

## Frameworks

| layer | framework | evidence |
|---|---|---|
| auth | bcrypt | package.json (manifest (dependencies)) |
| auth | jsonwebtoken | package.json (manifest (dependencies)) |
| orm | Prisma | package.json (manifest (dependencies)) |
| test | Jest | package.json (manifest (devDependencies)) |
| web | Express | package.json (manifest (dependencies)) |

## Architecture (inferred)

- **layered (controller / service / data)** (high): models, routes, services
- **data access: ORM** (medium): src/prisma/schema.prisma, src/prisma/schema.prisma, src/prisma/schema.prisma, src/prisma/schema.prisma

## Routes

| method | path | handler | auth | where |
|---|---|---|---|---|
| GET | `/` | (inline) | none-detected | src/main.ts:21 |
| GET | `/api/articles` | (inline) | optional | src/app/routes/article/article.controller.ts:30 |
| POST | `/api/articles` | (inline) | required | src/app/routes/article/article.controller.ts:71 |
| GET | `/api/articles/feed` | (inline) | required | src/app/routes/article/article.controller.ts:45 |
| DELETE | `/api/articles/:slug` | (inline) | required | src/app/routes/article/article.controller.ts:129 |
| GET | `/api/articles/:slug` | (inline) | optional | src/app/routes/article/article.controller.ts:87 |
| PUT | `/api/articles/:slug` | (inline) | required | src/app/routes/article/article.controller.ts:110 |
| GET | `/api/articles/:slug/comments` | (inline) | optional | src/app/routes/article/article.controller.ts:149 |
| POST | `/api/articles/:slug/comments` | (inline) | required | src/app/routes/article/article.controller.ts:170 |
| DELETE | `/api/articles/:slug/comments/:id` | (inline) | required | src/app/routes/article/article.controller.ts:190 |
| DELETE | `/api/articles/:slug/favorite` | (inline) | required | src/app/routes/article/article.controller.ts:230 |
| POST | `/api/articles/:slug/favorite` | (inline) | required | src/app/routes/article/article.controller.ts:210 |
| GET | `/api/profiles/:username` | (inline) | optional | src/app/routes/profile/profile.controller.ts:14 |
| DELETE | `/api/profiles/:username/follow` | (inline) | required | src/app/routes/profile/profile.controller.ts:54 |
| POST | `/api/profiles/:username/follow` | (inline) | required | src/app/routes/profile/profile.controller.ts:34 |
| GET | `/api/tags` | (inline) | optional | src/app/routes/tag/tag.controller.ts:13 |
| GET | `/api/user` | (inline) | required | src/app/routes/auth/auth.controller.ts:45 |
| PUT | `/api/user` | (inline) | required | src/app/routes/auth/auth.controller.ts:61 |
| POST | `/api/users` | (inline) | none-detected | src/app/routes/auth/auth.controller.ts:14 |
| POST | `/api/users/login` | (inline) | none-detected | src/app/routes/auth/auth.controller.ts:30 |

## Entities

- **Article** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:2): 8 fields, key id
- **Comment** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:24): 6 fields, key id
- **Tag** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:36): 2 fields, key id
- **User** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:44): 7 fields, key id
- **_UserFavorites** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:57): 2 fields, key -
- **_UserFollows** (sql-table, src/prisma/migrations/20210924225358_initial/migration.sql:63): 2 fields, key -
- **_ArticleToTag** (sql-table, src/prisma/migrations/20211001143221_implicit_tags/migration.sql:18): 2 fields, key -
- **Article** (prisma, src/prisma/schema.prisma:11): 8 fields, key id
- **Comment** (prisma, src/prisma/schema.prisma:26): 6 fields, key id
- **Tag** (prisma, src/prisma/schema.prisma:37): 2 fields, key id
- **User** (prisma, src/prisma/schema.prisma:43): 7 fields, key id

## External services and configuration

- Database: src/prisma/schema.prisma:3 (env var DATABASE_URL)
- host:api.realworld.io: src/prisma/seed.ts:21 (URL in code)
- env vars: DATABASE_URL, HOST, JWT_SECRET, NODE_ENV, PORT

## Authentication

- jwt: src/app/routes/auth/token.utils.ts:0 (jsonwebtoken)
- password-hashing: src/app/routes/auth/auth.service.ts:0 (bcryptjs)

## Duplicates

- exact-clone (1.0): src/app/routes/article/article.service.ts:562 favoriteArticle; src/app/routes/article/article.service.ts:608 unfavoriteArticle
- exact-clone (1.0): src/app/routes/profile/profile.service.ts:22 followUser; src/app/routes/profile/profile.service.ts:42 unfollowUser
- entity-defined-twice: src/prisma/schema.prisma:11; src/prisma/migrations/20210924225358_initial/migration.sql:2
- entity-defined-twice: src/prisma/schema.prisma:26; src/prisma/migrations/20210924225358_initial/migration.sql:24
- entity-defined-twice: src/prisma/schema.prisma:37; src/prisma/migrations/20210924225358_initial/migration.sql:36
- entity-defined-twice: src/prisma/schema.prisma:43; src/prisma/migrations/20210924225358_initial/migration.sql:44

## Documentation vs code

- no OpenAPI file or README endpoint list found

## Coverage

- unreadable: 0; limits hit: 0; parse failures: 0
- JS/TS, Go and Java/Kotlin facts are lexical (tokens and patterns), not parsed; Python is parsed with ast; SQL with a DDL parser.

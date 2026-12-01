# Evidence registry

VERIFIED 36 | PARTIALLY_VERIFIED 11 | INFERRED 0 | UNVERIFIED 0 | CONFLICTING 0 | OUTDATED 0

| claim | status | type | evidence (valid / other) | statement |
|---|---|---|---|---|
| C0001 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | A has the feature 'Sign in' |
| C0002 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | A has the feature 'Sign out' |
| C0003 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 3/0 | A has the feature 'Members-only pages' |
| C0004 | VERIFIED | existence | source-code 1/0 | A serves GET / (auth: none-detected) |
| C0005 | VERIFIED | existence | source-code 1/0 | A serves GET /login (auth: none-detected) |
| C0006 | VERIFIED | existence | source-code 1/0 | A serves POST /login (auth: none-detected) |
| C0007 | VERIFIED | existence | source-code 1/0 | A serves GET /logout (auth: none-detected) |
| C0008 | VERIFIED | existence | source-code 1/0 | A serves GET /restricted (auth: required) |
| C0009 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'List articles' |
| C0010 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Read an article' |
| C0011 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | B has the feature 'Write an article' |
| C0012 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Edit own article' |
| C0013 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Delete own article' |
| C0014 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Read comments' |
| C0015 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | B has the feature 'Comment on an article' |
| C0016 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Delete own comment' |
| C0017 | VERIFIED | existence | source-code 1/0 | B serves GET / (auth: none-detected) |
| C0018 | VERIFIED | existence | source-code 1/0 | B serves GET /api/articles (auth: optional) |
| C0019 | VERIFIED | existence | source-code 1/0 | B serves POST /api/articles (auth: required) |
| C0020 | VERIFIED | existence | source-code 1/0 | B serves GET /api/articles/feed (auth: required) |
| C0021 | VERIFIED | existence | source-code 1/0 | B serves DELETE /api/articles/:slug (auth: required) |
| C0022 | VERIFIED | existence | source-code 1/0 | B serves GET /api/articles/:slug (auth: optional) |
| C0023 | VERIFIED | existence | source-code 1/0 | B serves PUT /api/articles/:slug (auth: required) |
| C0024 | VERIFIED | existence | source-code 1/0 | B serves GET /api/articles/:slug/comments (auth: optional) |
| C0025 | VERIFIED | existence | source-code 1/0 | B serves POST /api/articles/:slug/comments (auth: required) |
| C0026 | VERIFIED | existence | source-code 1/0 | B serves DELETE /api/articles/:slug/comments/:id (auth: required) |
| C0027 | VERIFIED | existence | source-code 1/0 | B serves DELETE /api/articles/:slug/favorite (auth: required) |
| C0028 | VERIFIED | existence | source-code 1/0 | B serves POST /api/articles/:slug/favorite (auth: required) |
| C0029 | VERIFIED | existence | source-code 1/0 | B serves GET /api/profiles/:username (auth: optional) |
| C0030 | VERIFIED | existence | source-code 1/0 | B serves DELETE /api/profiles/:username/follow (auth: required) |
| C0031 | VERIFIED | existence | source-code 1/0 | B serves POST /api/profiles/:username/follow (auth: required) |
| C0032 | VERIFIED | existence | source-code 1/0 | B serves GET /api/tags (auth: optional) |
| C0033 | VERIFIED | existence | source-code 1/0 | B serves GET /api/user (auth: required) |
| C0034 | VERIFIED | existence | source-code 1/0 | B serves PUT /api/user (auth: required) |
| C0035 | VERIFIED | existence | source-code 1/0 | B serves POST /api/users (auth: none-detected) |
| C0036 | VERIFIED | existence | source-code 1/0 | B serves POST /api/users/login (auth: none-detected) |
| C0037 | VERIFIED | structure | source-code 1/0 | B stores Article (8 fields) |
| C0038 | VERIFIED | structure | source-code 1/0 | B stores Comment (6 fields) |
| C0039 | VERIFIED | structure | source-code 1/0 | B stores Tag (2 fields) |
| C0040 | VERIFIED | structure | source-code 1/0 | B stores User (7 fields) |
| C0041 | VERIFIED | structure | source-code 1/0 | B stores _UserFavorites (2 fields) |
| C0042 | VERIFIED | structure | source-code 1/0 | B stores _UserFollows (2 fields) |
| C0043 | VERIFIED | structure | source-code 1/0 | B stores _ArticleToTag (2 fields) |
| C0044 | VERIFIED | behaviour | execution 5/0 | U01 'Member sessions' works in the built app |
| C0045 | VERIFIED | behaviour | execution 3/0 | U02 'Read articles' works in the built app |
| C0046 | VERIFIED | behaviour | execution 4/0 | U03 'Write, edit and delete own articles' works in the built app |
| C0047 | VERIFIED | behaviour | execution 3/0 | U04 'Comments' works in the built app |

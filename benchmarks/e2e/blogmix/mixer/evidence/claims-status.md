# Evidence registry

VERIFIED 59 | PARTIALLY_VERIFIED 12 | INFERRED 0 | UNVERIFIED 0 | CONFLICTING 0 | OUTDATED 0

| claim | status | type | evidence (valid / other) | statement |
|---|---|---|---|---|
| C0001 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | A has the feature 'Register an account' |
| C0002 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 3/0 | A has the feature 'Log in and log out' |
| C0003 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | A has the feature 'Read all posts' |
| C0004 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | A has the feature 'Write a post' |
| C0005 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | A has the feature 'Edit own post' |
| C0006 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | A has the feature 'Delete own post' |
| C0007 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | A serves GET / (auth: none-detected) |
| C0008 | VERIFIED | existence | source-code 1/0 | A serves GET /auth/login (auth: none-detected) |
| C0009 | VERIFIED | existence | source-code 1/0 | A serves POST /auth/login (auth: none-detected) |
| C0010 | VERIFIED | existence | source-code 1/0 | A serves GET /auth/logout (auth: none-detected) |
| C0011 | VERIFIED | existence | source-code 1/0 | A serves GET /auth/register (auth: none-detected) |
| C0012 | VERIFIED | existence | source-code 1/0 | A serves POST /auth/register (auth: none-detected) |
| C0013 | VERIFIED | existence | source-code 1/0 | A serves GET /create (auth: required) |
| C0014 | VERIFIED | existence | source-code 1/0 | A serves POST /create (auth: required) |
| C0015 | VERIFIED | existence | source-code 1/0 | A serves GET /hello (auth: none-detected) |
| C0016 | VERIFIED | existence | source-code 1/0 | A serves POST /<int:id>/delete (auth: required) |
| C0017 | VERIFIED | existence | source-code 1/0 | A serves GET /<int:id>/update (auth: required) |
| C0018 | VERIFIED | existence | source-code 1/0 | A serves POST /<int:id>/update (auth: required) |
| C0019 | VERIFIED | structure | source-code 1/0 | A stores user (3 fields) |
| C0020 | VERIFIED | structure | source-code 1/0 | A stores post (5 fields) |
| C0021 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 3/0 | B has the feature 'Follow a user' |
| C0022 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 3/0 | B has the feature 'Unfollow a user' |
| C0023 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | B has the feature 'Feed of followed posts' |
| C0024 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 2/0 | B has the feature 'Follower and following counts' |
| C0025 | PARTIALLY_VERIFIED (location only (no symbol check)) | existence | source-code 1/0 | B has the feature 'Explore all posts' |
| C0026 | VERIFIED | existence | source-code 1/0 | B serves GET / (auth: required) |
| C0027 | VERIFIED | existence | source-code 1/0 | B serves POST / (auth: required) |
| C0028 | VERIFIED | existence | source-code 1/0 | B serves DELETE /api/tokens (auth: required) |
| C0029 | VERIFIED | existence | source-code 1/0 | B serves POST /api/tokens (auth: required) |
| C0030 | VERIFIED | existence | source-code 1/0 | B serves GET /api/users (auth: required) |
| C0031 | VERIFIED | existence | source-code 1/0 | B serves POST /api/users (auth: none-detected) |
| C0032 | VERIFIED | existence | source-code 1/0 | B serves GET /api/users/<int:id> (auth: required) |
| C0033 | VERIFIED | existence | source-code 1/0 | B serves PUT /api/users/<int:id> (auth: required) |
| C0034 | VERIFIED | existence | source-code 1/0 | B serves GET /api/users/<int:id>/followers (auth: required) |
| C0035 | VERIFIED | existence | source-code 1/0 | B serves GET /api/users/<int:id>/following (auth: required) |
| C0036 | VERIFIED | existence | source-code 1/0 | B serves GET /auth/login (auth: in-handler-check) |
| C0037 | VERIFIED | existence | source-code 1/0 | B serves POST /auth/login (auth: in-handler-check) |
| C0038 | VERIFIED | existence | source-code 1/0 | B serves GET /auth/logout (auth: none-detected) |
| C0039 | VERIFIED | existence | source-code 1/0 | B serves GET /auth/register (auth: in-handler-check) |
| C0040 | VERIFIED | existence | source-code 1/0 | B serves POST /auth/register (auth: in-handler-check) |
| C0041 | VERIFIED | existence | source-code 1/0 | B serves GET /auth/reset_password/<token> (auth: in-handler-check) |
| C0042 | VERIFIED | existence | source-code 1/0 | B serves POST /auth/reset_password/<token> (auth: in-handler-check) |
| C0043 | VERIFIED | existence | source-code 1/0 | B serves GET /auth/reset_password_request (auth: in-handler-check) |
| C0044 | VERIFIED | existence | source-code 1/0 | B serves POST /auth/reset_password_request (auth: in-handler-check) |
| C0045 | VERIFIED | existence | source-code 1/0 | B serves GET /edit_profile (auth: required) |
| C0046 | VERIFIED | existence | source-code 1/0 | B serves POST /edit_profile (auth: required) |
| C0047 | VERIFIED | existence | source-code 1/0 | B serves GET /explore (auth: required) |
| C0048 | VERIFIED | existence | source-code 1/0 | B serves GET /export_posts (auth: required) |
| C0049 | VERIFIED | existence | source-code 1/0 | B serves POST /follow/<username> (auth: required) |
| C0050 | VERIFIED | existence | source-code 1/0 | B serves GET /index (auth: required) |
| C0051 | VERIFIED | existence | source-code 1/0 | B serves POST /index (auth: required) |
| C0052 | VERIFIED | existence | source-code 1/0 | B serves GET /messages (auth: required) |
| C0053 | VERIFIED | existence | source-code 1/0 | B serves GET /notifications (auth: required) |
| C0054 | VERIFIED | existence | source-code 1/0 | B serves GET /search (auth: required) |
| C0055 | VERIFIED | existence | source-code 1/0 | B serves GET /send_message/<recipient> (auth: required) |
| C0056 | VERIFIED | existence | source-code 1/0 | B serves POST /send_message/<recipient> (auth: required) |
| C0057 | VERIFIED | existence | source-code 1/0 | B serves POST /translate (auth: required) |
| C0058 | VERIFIED | existence | source-code 1/0 | B serves POST /unfollow/<username> (auth: required) |
| C0059 | VERIFIED | existence | source-code 1/0 | B serves GET /user/<username> (auth: required) |
| C0060 | VERIFIED | existence | source-code 1/0 | B serves GET /user/<username>/popup (auth: required) |
| C0061 | VERIFIED | structure | source-code 1/0 | B stores followers (2 fields) |
| C0062 | VERIFIED | structure | source-code 1/0 | B stores user (9 fields) |
| C0063 | VERIFIED | behaviour | execution 5/0 | U01 'Accounts' works in the built app |
| C0064 | VERIFIED | behaviour | execution 1/0 | U02 'Read all posts' works in the built app |
| C0065 | VERIFIED | behaviour | execution 4/0 | U03 'Write, edit and delete own posts' works in the built app |
| C0066 | VERIFIED | behaviour | execution 7/0 | U04 'Follow and unfollow' works in the built app |
| C0067 | VERIFIED | behaviour | execution 3/0 | U05 'Feed of followed posts' works in the built app |
| C0068 | VERIFIED | structure | source-code 1/0 | B stores post (5 fields) |
| C0069 | VERIFIED | structure | source-code 1/0 | B stores message (5 fields) |
| C0070 | VERIFIED | structure | source-code 1/0 | B stores notification (5 fields) |
| C0071 | VERIFIED | structure | source-code 1/0 | B stores task (5 fields) |

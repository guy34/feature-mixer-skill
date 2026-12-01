# Microblog (B): reverse-engineering report

App id: B · Access: open-source · Licence: MIT · Code reuse: allowed
Coverage: partial · Size: L

## Summary

Microblog is a Twitter-like Flask app. In the studied slice members follow and unfollow each other and the home page shows posts from people they follow. Much else exists outside the slice (B-E12).

## Sources used

| Ref | Kind | Location | Accessed | Notes |
| --- | --- | --- | --- | --- |
| B-R01 | local-directory | sources/microblog | 2026-11-10 | miguelgrinberg/microblog at a975ef6, MIT (LICENSE); slice: following and the followed feed |

## Evidence

| Id | Source | Basis | Locator | What it shows |
| --- | --- | --- | --- | --- |
| B-E01 | B-R01 | observed | `sources/microblog/app/models.py:88` | followers association table: (follower_id, followed_id), both -> user.id, composite primary key |
| B-E02 | B-R01 | observed | `sources/microblog/app/models.py:98` | User model: id, username, email, password_hash, about_me, last_seen, message and token fields |
| B-E03 | B-R01 | observed | `sources/microblog/app/models.py:142` | follow() adds only when not already following; unfollow() removes only when following |
| B-E04 | B-R01 | observed | `sources/microblog/app/models.py:163` | following_posts(): posts by followed users and by the user themself, newest first |
| B-E05 | B-R01 | observed | `sources/microblog/app/main/routes.py:114` | POST /follow/<username>: login required; unknown user -> flash + redirect to index; following yourself refused |
| B-E06 | B-R01 | observed | `sources/microblog/app/main/routes.py:135` | POST /unfollow/<username>: same checks as follow |
| B-E07 | B-R01 | observed | `sources/microblog/app/main/routes.py:25` | GET/POST / and /index: login required; shows following_posts(); POST writes a post |
| B-E08 | B-R01 | observed | `sources/microblog/app/main/routes.py:71` | GET /user/<username>: profile with the user's posts and follow / unfollow form |
| B-E09 | B-R01 | observed | `sources/microblog/app/models.py:155` | followers_count() and following_count() |
| B-E10 | B-R01 | observed | `sources/microblog/app/main/routes.py:54` | GET /explore: every post, login required |
| B-E11 | B-R01 | observed | `mixer/sources/B-microblog/security-audit.json` | security_audit.py confirmed: SECRET_KEY falls back to a literal at config.py:9; potential: shell command with a CLI argument at app/cli.py:20 |
| B-E12 | B-R01 | observed | `mixer/sources/B-microblog/intel.json` | out of the slice (seen, not studied): private messages, notifications, full-text search (Elasticsearch), translation, REST API with tokens, password reset by email, background export (RQ) |

## Features

### B-F01 Follow a user

- **Evidence:** B-E01, B-E03, B-E05
- **Description:** Follow another member to see their posts in your feed.
- **Observed behaviour:** POST /follow/<username> from the profile page; flash 'You are following X!'.
- **Business logic:** Cannot follow yourself; following twice has no effect; unknown username refused.
- **Data requirements:** ['followers(follower_id, followed_id)']
- **Dependencies:** none
- **Basis / confidence:** observed / high

### B-F02 Unfollow a user

- **Evidence:** B-E01, B-E03, B-E06
- **Description:** Stop following a member.
- **Observed behaviour:** POST /unfollow/<username>.
- **Business logic:** Unfollowing someone you do not follow has no effect.
- **Data requirements:** ['followers']
- **Dependencies:** B-F01
- **Basis / confidence:** observed / high

### B-F03 Feed of followed posts

- **Evidence:** B-E04, B-E07
- **Description:** The home page shows posts by people you follow and your own.
- **Observed behaviour:** GET / when signed in.
- **Business logic:** Own posts included; newest first; paginated.
- **Data requirements:** ['post join followers']
- **Dependencies:** B-F01
- **Basis / confidence:** observed / high

### B-F04 Follower and following counts

- **Evidence:** B-E08, B-E09
- **Description:** Profiles show how many follow the user and how many they follow.
- **Observed behaviour:** GET /user/<username>.
- **Business logic:** Counts from the followers table.
- **Data requirements:** ['followers']
- **Dependencies:** B-F01
- **Basis / confidence:** observed / high

### B-F05 Explore all posts

- **Evidence:** B-E10
- **Description:** Signed-in users can browse every post.
- **Observed behaviour:** GET /explore; login required (A shows all posts without login).
- **Business logic:** Newest first; paginated.
- **Data requirements:** ['post']
- **Dependencies:** none
- **Basis / confidence:** observed / high

## Data model

- `followers`: follower_id integer, followed_id integer (B-E01)
- `user`: id integer, username text, email text, password_hash text, about_me text, last_seen timestamp (B-E02)

## Security notes

security_audit.py confirmed: SECRET_KEY falls back to a literal at config.py:9; potential: shell command with a CLI argument at app/cli.py:20

## Unknowns

- Features outside the slice were listed from intel.json, not studied (B-E12)

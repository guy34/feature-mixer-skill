# BlogMix: product requirements

Status: draft for the architecture approval · Sources: A Flaskr, B Microblog

## Problem
A small writing group wants to publish posts and keep up with the members they care about, without a large
social platform.

## Users
Members of the group (one role, member). Visitors can read posts without an account.

## Core loop
Read posts, follow the people you like, write your own, check your feed.

## Features
U01 Accounts (M01, M02) · U02 Read all posts (M03) · U03 Write, edit and delete own posts (M04-M06) ·
U04 Follow and unfollow (M07, M08) · U05 Feed (M09). Behaviour and evidence: `merge-plan.json`.

## User journeys
1. A visitor reads / and registers. 2. The member logs in and writes a post. 3. They follow another member
from that member's post. 4. /feed shows that member's posts and their own; after unfollowing, only their own.

## Acceptance criteria
- Anonymous requests to /create, /<id>/update, /<id>/delete, /follow/<u>, /unfollow/<u>, /feed are sent to /auth/login.
- Only the author can edit or delete a post (403 otherwise; 404 for a missing post).
- Following yourself is refused (400); following twice and unfollowing twice change nothing; an unknown user is 404.
- /feed lists followed members' posts and the member's own, newest first, and nothing else.
- / lists every post without a login.

## Non-functional requirements
SQLite, Python 3.8+, no network at run time. The secret key comes from the environment.

## Out of scope
Profiles and follower counts (M10, deferred), messages, notifications, search, translation, the REST API, email.

## Open questions
None blocking. Importing existing Microblog data is optional (design/migration-plan.md).

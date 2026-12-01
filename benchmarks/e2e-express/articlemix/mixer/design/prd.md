# ArticleMix: product requirements

Status: for the architecture approval · Sources: A Express auth example, B RealWorld Node/Express

## Problem
A small team wants one place to publish articles and discuss them, open to read, members-only to write.

## Users
Members (one role); anyone may read.

## Core loop
Sign in, write an article, read others', comment, tidy up your own.

## Features
U01 Member sessions (M01-M03) · U02 Read articles (M04, M05) · U03 Write, edit and delete own articles (M06-M08) ·
U04 Comments (M09-M11). Behaviour and evidence: `merge-plan.json`.

## User journeys
1. A member signs in and publishes an article. 2. Another member reads it and comments. 3. The first member edits the
title (the slug changes) and deletes a comment of theirs. 4. Strangers can read everything but change nothing.

## Acceptance criteria
- Without a session, every POST, PUT and DELETE except /api/login answers 401.
- Wrong username or password answers 401 and sets no session; a successful sign-in regenerates the session.
- An article needs a title, a description and a body (422 otherwise); its slug is unique.
- Only the author edits or deletes an article (403 otherwise; 404 when missing); deleting it deletes its comments.
- Only the author deletes a comment (403 otherwise); a comment id that belongs to another article is 404.

## Non-functional requirements
Node 22+, no build step, no network at run time; the secret from the environment.

## Out of scope
Registration, profiles, follows, favorites, tags.

## Open questions
None blocking.

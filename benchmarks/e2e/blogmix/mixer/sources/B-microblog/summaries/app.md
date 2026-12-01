# Module summary: app (B Microblog)

Index: `index.json` · Read on: 2026-11-10 · Files read: the files named below

## Purpose

Application package: models.py holds User, Post, Message, Notification, Task and the followers table (B-E01, B-E02); follow/unfollow/following_posts live on User (B-E03, B-E04). cli.py, search.py, translate.py, tasks.py, email.py are outside the slice.

## Features here

| Feature | Files | Notes |
| --- | --- | --- |
| B-F01, B-F02 Follow / unfollow (model) | `app/models.py` | B-E01, B-E03 |
| B-F03 Feed query | `app/models.py` | B-E04 |
| B-F04 Counts | `app/models.py` | B-E09 |

# BlogMix: migration plan

Status: approved with the architecture · Source of risks: `compat/compatibility-report.md` (no migration listed after
the decisions) and the import plans below.

Nothing in this plan runs without the user's explicit approval (action `migration`).

## Steps

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | user, post, follows | create the schema (schema.sql) on an empty database | low | none (empty) | with the architecture |
| optional import 0001_user | user | Microblog users into user; password_hash -> password; email, about_me, last_seen, message and token fields archived | medium | none: archived in _fm_archive_user; users without a password hash are quarantined in _fm_rejected_user and must reset | not requested |
| optional import 0002_post | post | Microblog posts into post; timestamp -> created, user_id -> author_id, title computed from the body, language archived | low | none: archived | not requested |

Both import plans were verified by `plan_migration.py --verify` on a throw-away SQLite database (generated rows,
up, row and value checks, down refused after a new row, down restored byte for byte): `design/migrations/*.json`.

## Before running
- Backup: copy the database file; restore by copying it back.
- Dry run: run the import on a copy, compare counts (migrated + quarantined = source rows).
- Checks: no post without an author; no follows row pointing at a missing user.

## Existing data
BlogMix starts with an empty database. No Flaskr or Microblog data is imported in this run.

## Rollback
Each import has a down script that restores the table from the copy it keeps, and refuses if rows were added since.

## If a step fails part-way
1. Stop. 2. Record which steps completed. 3. Restore from the backup or run that step's down script.
4. Compare counts with those recorded before. 5. Tell the user; continue only with a new approval.

## Result
Not run: no data to import in this run.

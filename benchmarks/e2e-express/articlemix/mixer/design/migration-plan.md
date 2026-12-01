# ArticleMix: migration plan

Status: approved with the architecture · Risks from `compat/compatibility-report.md` (no migration listed) and the
import plan below. Nothing here runs without the user's explicit approval (action `migration`).

## Steps

| Migration | Entity | Step | Risk | Data that could be lost | Approval |
| --- | --- | --- | --- | --- | --- |
| new database | member, article, comment | create the schema on an empty database | low | none (empty) | with the architecture |
| optional import 0001_article | article | RealWorld articles; createdAt, updatedAt, authorId renamed | medium | none; but authorId points at RealWorld's User: its users must first become members with the same ids, and their bcrypt hashes cannot become pbkdf2 hashes, so they would have to set new passwords | not requested |

`design/migrations/0001_article.json`: verified by `plan_migration.py --verify` on a throw-away SQLite database.

## Before running
Back up the database file; dry run on a copy; compare counts.

## Existing data
ArticleMix starts empty; nothing is imported in this run.

## Rollback
The import's down script restores the table from the copy it keeps; it refuses if rows were added since.

## If a step fails part-way
Stop, record the steps done, restore from the backup or run the down script, compare counts, tell the user.

## Result
Not run.

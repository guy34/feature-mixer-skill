-- Feature Mixer 3.2.0 migration plan for post (SQLite). Generated; review before use.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE "_fm_old_post" AS SELECT * FROM "post";
CREATE TABLE "_fm_rejected_post" AS SELECT * FROM "post" WHERE 0;
CREATE TABLE "_fm_archive_post" AS SELECT "id" AS _fm_key, "language" FROM "post" WHERE NOT (0);
CREATE TABLE "_fm_new_post" (
  "id" INTEGER PRIMARY KEY,
  "author_id" INTEGER NOT NULL,
  "created" TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  "title" TEXT NOT NULL,
  "body" TEXT NOT NULL
);
INSERT INTO "_fm_new_post" ("id", "author_id", "created", "title", "body")
  SELECT "id", "user_id", "timestamp", (CASE WHEN length(body) > 60 THEN substr(body, 1, 57) || '...' ELSE body END), "body"
  FROM "post" WHERE NOT (0);
DROP TABLE "post";
ALTER TABLE "_fm_new_post" RENAME TO "post";
COMMIT;
PRAGMA foreign_keys = ON;

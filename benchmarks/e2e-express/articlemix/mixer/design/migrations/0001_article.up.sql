-- Feature Mixer 3.2.0 migration plan for Article (SQLite). Generated; review before use.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE "_fm_old_Article" AS SELECT * FROM "Article";
CREATE TABLE "_fm_rejected_Article" AS SELECT * FROM "Article" WHERE 0;
CREATE TABLE "_fm_archive_Article" AS SELECT "id" AS _fm_key FROM "Article" WHERE NOT (0);
CREATE TABLE "_fm_new_Article" (
  "id" INTEGER PRIMARY KEY,
  "slug" TEXT NOT NULL UNIQUE,
  "title" TEXT NOT NULL,
  "description" TEXT NOT NULL,
  "body" TEXT NOT NULL,
  "created_at" TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  "updated_at" TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  "author_id" INTEGER NOT NULL
);
INSERT INTO "_fm_new_Article" ("id", "slug", "title", "description", "body", "created_at", "updated_at", "author_id")
  SELECT "id", "slug", "title", "description", "body", "createdAt", "updatedAt", "authorId"
  FROM "Article" WHERE NOT (0);
DROP TABLE "Article";
ALTER TABLE "_fm_new_Article" RENAME TO "article";
COMMIT;
PRAGMA foreign_keys = ON;

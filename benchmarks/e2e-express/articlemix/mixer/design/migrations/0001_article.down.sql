-- Restores Article exactly as it was before up, from the copy up kept (_fm_old_Article).
-- Aborts if rows were added or removed since up ran: restoring the copy would lose them.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TEMP TABLE _fm_guard (ok INTEGER CHECK (ok = 1));
INSERT INTO _fm_guard SELECT (SELECT count(*) FROM "article") + (SELECT count(*) FROM "_fm_rejected_Article") = (SELECT count(*) FROM "_fm_old_Article");
DROP TABLE _fm_guard;
DROP TABLE "article";
CREATE TABLE "Article" (
  "id" INTEGER PRIMARY KEY,
  "slug" TEXT NOT NULL,
  "title" TEXT NOT NULL,
  "description" TEXT NOT NULL,
  "body" TEXT NOT NULL,
  "createdAt" TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  "updatedAt" TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  "authorId" INTEGER NOT NULL
);
INSERT INTO "Article" SELECT * FROM "_fm_old_Article";
DROP TABLE "_fm_old_Article";
DROP TABLE "_fm_archive_Article";
DROP TABLE "_fm_rejected_Article";
COMMIT;
PRAGMA foreign_keys = ON;

-- Restores post exactly as it was before up, from the copy up kept (_fm_old_post).
-- Aborts if rows were added or removed since up ran: restoring the copy would lose them.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TEMP TABLE _fm_guard (ok INTEGER CHECK (ok = 1));
INSERT INTO _fm_guard SELECT (SELECT count(*) FROM "post") + (SELECT count(*) FROM "_fm_rejected_post") = (SELECT count(*) FROM "_fm_old_post");
DROP TABLE _fm_guard;
DROP TABLE "post";
CREATE TABLE "post" (
  "id" INTEGER PRIMARY KEY,
  "body" TEXT NOT NULL,
  "timestamp" TEXT NOT NULL,
  "user_id" INTEGER NOT NULL,
  "language" TEXT
);
INSERT INTO "post" SELECT * FROM "_fm_old_post";
DROP TABLE "_fm_old_post";
DROP TABLE "_fm_archive_post";
DROP TABLE "_fm_rejected_post";
COMMIT;
PRAGMA foreign_keys = ON;

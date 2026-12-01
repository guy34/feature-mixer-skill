-- Restores user exactly as it was before up, from the copy up kept (_fm_old_user).
-- Aborts if rows were added or removed since up ran: restoring the copy would lose them.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TEMP TABLE _fm_guard (ok INTEGER CHECK (ok = 1));
INSERT INTO _fm_guard SELECT (SELECT count(*) FROM "user") + (SELECT count(*) FROM "_fm_rejected_user") = (SELECT count(*) FROM "_fm_old_user");
DROP TABLE _fm_guard;
DROP TABLE "user";
CREATE TABLE "user" (
  "id" INTEGER PRIMARY KEY,
  "username" TEXT NOT NULL UNIQUE,
  "email" TEXT NOT NULL UNIQUE,
  "password_hash" TEXT,
  "about_me" TEXT,
  "last_seen" TEXT,
  "last_message_read_time" TEXT,
  "token" TEXT UNIQUE,
  "token_expiration" TEXT
);
INSERT INTO "user" SELECT * FROM "_fm_old_user";
DROP TABLE "_fm_old_user";
DROP TABLE "_fm_archive_user";
DROP TABLE "_fm_rejected_user";
COMMIT;
PRAGMA foreign_keys = ON;

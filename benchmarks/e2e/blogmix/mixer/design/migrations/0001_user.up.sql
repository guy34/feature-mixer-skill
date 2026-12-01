-- Feature Mixer 3.2.0 migration plan for user (SQLite). Generated; review before use.
PRAGMA foreign_keys = OFF;
BEGIN;
CREATE TABLE "_fm_old_user" AS SELECT * FROM "user";
CREATE TABLE "_fm_rejected_user" AS SELECT * FROM "user" WHERE ("password_hash" IS NULL);
CREATE TABLE "_fm_archive_user" AS SELECT "id" AS _fm_key, "email", "about_me", "last_seen", "last_message_read_time", "token", "token_expiration" FROM "user" WHERE NOT (("password_hash" IS NULL));
CREATE TABLE "_fm_new_user" (
  "id" INTEGER PRIMARY KEY,
  "username" TEXT NOT NULL UNIQUE,
  "password" TEXT NOT NULL
);
INSERT INTO "_fm_new_user" ("id", "username", "password")
  SELECT "id", "username", "password_hash"
  FROM "user" WHERE NOT (("password_hash" IS NULL));
DROP TABLE "user";
ALTER TABLE "_fm_new_user" RENAME TO "user";
COMMIT;
PRAGMA foreign_keys = ON;

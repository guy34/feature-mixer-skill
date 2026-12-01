-- BlogMix schema (V1 accounts and posts from Flaskr; V2 follows, rebuilt from Microblog). Drops existing tables: only for a new database.
PRAGMA foreign_keys = ON;
DROP TABLE IF EXISTS follows;
DROP TABLE IF EXISTS post;
DROP TABLE IF EXISTS user;

CREATE TABLE user (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL
);

CREATE TABLE post (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  author_id INTEGER NOT NULL,
  created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  FOREIGN KEY (author_id) REFERENCES user (id)
);

-- V2: who follows whom (Microblog's followers table, D03); an existing V1 database gets it from
-- migrations/0001_follows.up.sql instead of this file.
CREATE TABLE follows (
  follower_id INTEGER NOT NULL REFERENCES user (id) ON DELETE CASCADE,
  followed_id INTEGER NOT NULL REFERENCES user (id) ON DELETE CASCADE,
  PRIMARY KEY (follower_id, followed_id),
  CHECK (follower_id <> followed_id)
);

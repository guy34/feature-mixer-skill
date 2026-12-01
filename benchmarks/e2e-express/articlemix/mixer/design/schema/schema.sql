-- ArticleMix schema (designed in the architecture phase; the app's db/schema.sql is built from it)
CREATE TABLE member (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  salt TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE TABLE article (
  id INTEGER PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  body TEXT NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  author_id INTEGER NOT NULL REFERENCES member (id) ON DELETE CASCADE
);
CREATE TABLE comment (
  id INTEGER PRIMARY KEY,
  body TEXT NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  article_id INTEGER NOT NULL REFERENCES article (id) ON DELETE CASCADE,
  author_id INTEGER NOT NULL REFERENCES member (id) ON DELETE CASCADE
);

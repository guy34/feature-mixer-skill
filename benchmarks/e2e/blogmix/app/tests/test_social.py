"""U04 follow and unfollow, U05 feed, and the V1 -> V2 migration (follows table)."""

import os
import sqlite3
import tempfile
import unittest

from .support import AppTest

HERE = os.path.dirname(os.path.abspath(__file__))
MIGRATIONS = os.path.join(HERE, "..", "blogmix", "migrations")
V1_SCHEMA = """
CREATE TABLE user (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
CREATE TABLE post (id INTEGER PRIMARY KEY AUTOINCREMENT, author_id INTEGER NOT NULL,
  created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, title TEXT NOT NULL, body TEXT NOT NULL,
  FOREIGN KEY (author_id) REFERENCES user (id));
"""


class FollowTest(AppTest):
    def setUp(self):
        super().setUp()
        for name in ("ann", "bob", "cat"):
            self.register(name)
        self.login("ann")

    def follows(self):
        return sorted(tuple(r) for r in self.query("SELECT follower_id, followed_id FROM follows"))

    def test_follow_and_unfollow_need_a_login(self):
        self.logout()
        for url in ("/follow/bob", "/unfollow/bob", "/feed"):
            r = self.client.post(url) if "follow" in url else self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.headers["Location"].endswith("/auth/login"), url)

    def test_follow_is_recorded_once(self):
        self.assertEqual(self.client.post("/follow/bob").status_code, 302)
        self.client.post("/follow/bob")
        self.assertEqual(self.follows(), [(1, 2)])

    def test_cannot_follow_yourself_or_nobody(self):
        self.assertEqual(self.client.post("/follow/ann").status_code, 400)
        self.assertEqual(self.client.post("/follow/zed").status_code, 404)
        self.assertEqual(self.client.post("/unfollow/zed").status_code, 404)
        self.assertEqual(self.follows(), [])

    def test_unfollow(self):
        self.client.post("/follow/bob")
        self.client.post("/follow/cat")
        self.client.post("/unfollow/bob")
        self.client.post("/unfollow/bob")  # not following any more: nothing changes
        self.assertEqual(self.follows(), [(1, 3)])

    def test_database_refuses_self_follow_and_cascades_deletes(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.query("INSERT INTO follows VALUES (1, 1)")
        self.client.post("/follow/bob")
        self.query("DELETE FROM user WHERE id = 2")
        self.assertEqual(self.follows(), [])

    def test_index_offers_follow_and_unfollow(self):
        self.logout()
        self.login("bob")
        self.post("bob's post")
        self.logout()
        self.login("ann")
        self.assertIn(b"Follow bob", self.client.get("/").data)
        self.client.post("/follow/bob")
        self.assertIn(b"Unfollow bob", self.client.get("/").data)


class FeedTest(AppTest):
    def setUp(self):
        super().setUp()
        for name in ("ann", "bob", "cat"):
            self.register(name)
            self.login(name)
            self.post(f"{name} says hi")
            self.logout()
        self.query("UPDATE post SET created = '2020-01-0' || id || ' 00:00:00'")
        self.login("ann")

    def test_feed_shows_followed_and_own_posts_newest_first(self):
        page = self.client.get("/feed").data
        self.assertIn(b"ann says hi", page)
        self.assertNotIn(b"bob says hi", page)
        self.client.post("/follow/cat")
        page = self.client.get("/feed").data
        self.assertIn(b"cat says hi", page)
        self.assertNotIn(b"bob says hi", page)
        self.assertLess(page.index(b"cat says hi"), page.index(b"ann says hi"))

    def test_unfollowed_posts_leave_the_feed(self):
        self.client.post("/follow/bob")
        self.assertIn(b"bob says hi", self.client.get("/feed").data)
        self.client.post("/unfollow/bob")
        self.assertNotIn(b"bob says hi", self.client.get("/feed").data)

    def test_public_list_still_shows_everything(self):
        self.logout()
        page = self.client.get("/").data
        for name in (b"ann", b"bob", b"cat"):
            self.assertIn(name + b" says hi", page)


class MigrationTest(unittest.TestCase):
    def test_v1_database_gains_follows_and_loses_nothing(self):
        fd, path = tempfile.mkstemp()
        os.close(fd)
        try:
            con = sqlite3.connect(path)
            con.executescript(V1_SCHEMA)
            con.execute("INSERT INTO user (username, password) VALUES ('ann', 'h'), ('bob', 'h')")
            con.execute("INSERT INTO post (author_id, title, body) VALUES (1, 't', 'b')")
            con.commit()
            before = (con.execute("SELECT * FROM user").fetchall(), con.execute("SELECT * FROM post").fetchall())
            with open(os.path.join(MIGRATIONS, "0001_follows.up.sql")) as f:
                con.executescript(f.read())
            con.execute("INSERT INTO follows VALUES (1, 2)")
            con.commit()
            self.assertEqual((con.execute("SELECT * FROM user").fetchall(),
                              con.execute("SELECT * FROM post").fetchall()), before)
            with open(os.path.join(MIGRATIONS, "0001_follows.up.sql")) as f:
                con.executescript(f.read())  # safe to run twice
            self.assertEqual(con.execute("SELECT count(*) FROM follows").fetchone()[0], 1)
            with open(os.path.join(MIGRATIONS, "0001_follows.down.sql")) as f:
                con.executescript(f.read())
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertNotIn("follows", tables)
            self.assertEqual((con.execute("SELECT * FROM user").fetchall(),
                              con.execute("SELECT * FROM post").fetchall()), before)
            con.close()
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()

"""U01 accounts, U02 read all posts, U03 write / edit / delete own posts."""

import os
import unittest

from blogmix import create_app

from .support import AppTest


class AccountsTest(AppTest):
    def test_register_then_login_and_logout(self):
        r = self.register("ann")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/auth/login"))
        stored = self.query("SELECT password FROM user WHERE username = 'ann'")[0][0]
        self.assertNotEqual(stored, "pw")  # hashed
        r = self.login("ann")
        self.assertEqual(r.status_code, 302)
        with self.client.session_transaction() as s:
            self.assertIn("user_id", s)
        self.logout()
        with self.client.session_transaction() as s:
            self.assertNotIn("user_id", s)

    def test_register_rules(self):
        self.assertIn(b"Username is required.", self.register("").data)
        self.assertIn(b"Password is required.", self.register("bob", "").data)
        self.register("bob")
        self.assertIn(b"already registered", self.register("bob").data)

    def test_wrong_credentials(self):
        self.register("ann")
        self.assertIn(b"Incorrect username.", self.login("nobody").data)
        self.assertIn(b"Incorrect password.", self.login("ann", "nope").data)

    def test_protected_pages_redirect_to_login(self):
        for method, url in (("get", "/create"), ("post", "/create"), ("get", "/1/update"), ("post", "/1/update"),
                            ("post", "/1/delete")):
            r = getattr(self.client, method)(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.headers["Location"].endswith("/auth/login"), url)

    def test_no_secret_key_refuses_to_start(self):
        old = os.environ.pop("BLOGMIX_SECRET_KEY", None)
        try:
            with self.assertRaises(RuntimeError):
                create_app({"TESTING": True, "DATABASE": self.path})
        finally:
            if old is not None:
                os.environ["BLOGMIX_SECRET_KEY"] = old


class PostsTest(AppTest):
    def setUp(self):
        super().setUp()
        self.register("ann")
        self.register("bob")
        self.login("ann")

    def test_everyone_reads_all_posts_newest_first(self):
        self.post("first")
        self.query("UPDATE post SET created = '2020-01-01 00:00:00'")
        self.post("second")
        self.logout()
        page = self.client.get("/").data
        self.assertIn(b"first", page)
        self.assertIn(b"second", page)
        self.assertLess(page.index(b"second"), page.index(b"first"))

    def test_write_requires_a_title(self):
        self.assertIn(b"Title is required.", self.post("").data)
        self.assertEqual(len(self.query("SELECT * FROM post")), 0)
        self.post("hello", "world")
        self.assertEqual([tuple(r) for r in self.query("SELECT title, body, author_id FROM post")],
                         [("hello", "world", 1)])

    def test_author_edits_and_deletes(self):
        self.post("hello")
        self.client.post("/1/update", data={"title": "changed", "body": "x"})
        self.assertEqual(self.query("SELECT title FROM post WHERE id = 1")[0][0], "changed")
        self.client.post("/1/delete")
        self.assertEqual(len(self.query("SELECT * FROM post")), 0)

    def test_only_the_author_may_change_a_post(self):
        self.post("hello")
        self.logout()
        self.login("bob")
        self.assertEqual(self.client.get("/1/update").status_code, 403)
        self.assertEqual(self.client.post("/1/update", data={"title": "x", "body": "y"}).status_code, 403)
        self.assertEqual(self.client.post("/1/delete").status_code, 403)
        self.assertEqual(self.query("SELECT title FROM post")[0][0], "hello")

    def test_missing_post_is_404(self):
        self.assertEqual(self.client.get("/99/update").status_code, 404)
        self.assertEqual(self.client.post("/99/delete").status_code, 404)


if __name__ == "__main__":
    unittest.main()
